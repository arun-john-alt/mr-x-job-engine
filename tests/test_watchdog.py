"""The recovery watchdog: when it dispatches, when it waits, and the one condition that fails its run."""
import contextlib
import datetime as dt
import io
import json
import unittest
import urllib.error
from unittest import mock

from scripts import watchdog
from scripts.watchdog import ALERT_AFTER, BUDGET, decide, overdue, timestamp

NOW = dt.datetime(2026, 12, 30, 12, tzinfo=dt.timezone.utc)
REPO = 'example/mr-x-job-engine'
DISPATCH_SCAN = ('workflow', 'run', 'engine.yml', '--repo', REPO, '-f', 'scan=true', '-f', 'recovery=true')
DISPATCH_PUBLISH = ('workflow', 'run', 'engine.yml', '--repo', REPO, '-f', 'scan=false', '-f', 'recovery=true')


def research(hours, now=NOW):
    return {'checkedAt': (now - dt.timedelta(hours=hours)).isoformat()}


def recovery(minutes, now=NOW, status='completed'):
    # GitHub writes run times with a Z suffix.
    return dict(status=status, display_title='Recovery · mr.x engine', created_at=(now - dt.timedelta(minutes=minutes)).isoformat().replace('+00:00', 'Z'))


def used_budget(now=NOW):
    """A full budget of recovery runs inside the last 24 hours, the newest outside the 25-minute cooldown."""
    return [recovery(40 + 120 * index, now) for index in range(BUDGET)]


class BudgetAndAlertTests(unittest.TestCase):
    def test_the_thresholds_are_the_ones_the_run_history_supports(self):
        self.assertEqual((BUDGET, ALERT_AFTER), (8, 12 * 3600))

    def test_the_budget_is_spent_only_by_recovery_runs_of_the_last_24_hours(self):
        self.assertEqual(decide(research(3), None, used_budget()[:-1], NOW)[0], 'scan')
        self.assertEqual(decide(research(3), None, used_budget(), NOW)[0], 'wait')
        aged_out = used_budget()[:-1] + [recovery(24 * 60)]
        self.assertEqual(decide(research(3), None, aged_out, NOW)[0], 'scan')
        operator = [dict(run, display_title='mr.x engine') for run in used_budget()]
        self.assertEqual(decide(research(3), None, operator, NOW)[0], 'scan')

    def test_not_overdue_with_the_budget_used_waits(self):
        for hours in (2, 3, 6, 11.99):
            action, reason = decide(research(hours), None, used_budget(), NOW)
            self.assertEqual(action, 'wait', hours)
            self.assertIn('not yet 12 hours old', reason)

    def test_overdue_with_the_budget_used_alerts(self):
        for hours in (12, 13, 30, 72):
            action, reason = decide(research(hours), None, used_budget(), NOW)
            self.assertEqual(action, 'alert', hours)
            self.assertIn('more than 12 hours old', reason)

    def test_overdue_with_budget_left_dispatches(self):
        self.assertEqual(decide(research(13), None, [], NOW)[0], 'scan')
        self.assertEqual(decide(research(13), None, used_budget()[:-1], NOW)[0], 'scan')
        self.assertEqual(decide(research(72), research(72), [], NOW)[0], 'scan')

    def test_the_cooldown_and_an_active_run_still_come_first(self):
        self.assertEqual(decide(research(13), None, [recovery(10)], NOW), ('wait', 'Recovery cooldown: 25 minutes.'))
        self.assertEqual(decide(research(13), None, [recovery(25)], NOW)[0], 'scan')
        self.assertEqual(decide(research(13), None, [recovery(300, status='in_progress')], NOW)[0], 'wait')

    def test_a_published_copy_left_behind_counts_as_overdue(self):
        fresh, behind = research(0.5), research(13)
        # Committed research is current but the site still serves a check from 13 hours ago: deploys are failing.
        self.assertEqual(decide(fresh, behind, [], NOW)[0], 'publish')
        self.assertEqual(decide(fresh, behind, used_budget(), NOW)[0], 'alert')
        self.assertEqual(decide(fresh, research(3), used_budget(), NOW)[0], 'wait')
        self.assertTrue(overdue(fresh, behind, NOW))
        self.assertFalse(overdue(fresh, dict(fresh), NOW))
        # A site that could not be read says nothing about its age; only the committed check counts then.
        self.assertFalse(overdue(fresh, None, NOW))
        self.assertFalse(overdue(fresh, ['not', 'an', 'object'], NOW))

    def test_overdue_starts_at_twelve_hours_and_covers_a_missing_time(self):
        self.assertFalse(overdue(research(0), None, NOW))
        self.assertFalse(overdue(research(11.99), None, NOW))
        self.assertTrue(overdue(research(12), None, NOW))
        self.assertTrue(overdue({}, None, NOW))
        self.assertTrue(overdue({'checkedAt': 'not a date'}, None, NOW))
        # A time ahead of the clock is a clock fault, not old research: it is rescanned without failing the run.
        ahead = research(-1)
        self.assertFalse(overdue(ahead, None, NOW))
        self.assertEqual(decide(ahead, dict(ahead), [], NOW)[0], 'scan')


class StuckRunTests(unittest.TestCase):
    def test_a_run_stuck_in_an_active_state_stops_blocking_after_six_hours(self):
        self.assertEqual(decide(research(3), None, [recovery(5 * 60, status='queued')], NOW)[0], 'wait')
        self.assertEqual(decide(research(3), None, [recovery(6 * 60, status='queued')], NOW)[0], 'scan')
        self.assertEqual(decide(research(3), None, [recovery(3 * 24 * 60, status='waiting')], NOW)[0], 'scan')
        # A run whose start cannot be read is still treated as active.
        self.assertEqual(decide(research(3), None, [dict(recovery(10, status='in_progress'), created_at=None)], NOW)[0], 'wait')


class UnreadableTimeTests(unittest.TestCase):
    def test_an_unreadable_check_time_is_stale_not_a_crash(self):
        for bad in ('not a date', '', 20261230, 12.5, None, [], {}, '2026-12-30T11:00:00', '2026-13-45T00:00:00Z', b'2026-12-30T11:00:00Z'):
            self.assertEqual(decide({'checkedAt': bad}, None, [], NOW), ('scan', 'Employer discovery is stale or missing.'), repr(bad))
            self.assertEqual(decide({'checkedAt': bad}, {'checkedAt': bad}, used_budget(), NOW)[0], 'alert', repr(bad))
        self.assertEqual(decide({}, None, [], NOW)[0], 'scan')

    def test_an_unreadable_run_time_is_left_out_of_the_budget(self):
        broken = [dict(recovery(60), created_at=value) for value in (None, 'yesterday', 7)] + [dict(status='completed', display_title='Recovery · mr.x engine')]
        self.assertEqual(decide(research(3), None, broken, NOW)[0], 'scan')
        self.assertEqual(decide(research(3), None, broken + used_budget()[:-1], NOW)[0], 'scan')
        self.assertEqual(decide(research(3), None, broken + used_budget(), NOW)[0], 'wait')

    def test_times_are_compared_as_instants_whatever_their_zone(self):
        instant = dt.datetime(2026, 12, 30, 11, tzinfo=dt.timezone.utc)
        for stamp in ('2026-12-30T11:00:00Z', '2026-12-30T11:00:00+00:00', '2026-12-30T16:30:00+05:30'):
            self.assertEqual(timestamp(stamp), instant, stamp)
            self.assertEqual(decide({'checkedAt': stamp}, {'checkedAt': stamp}, [], NOW)[0], 'healthy', stamp)
        self.assertIsNone(timestamp('2026-12-30T11:00:00'))
        self.assertEqual(decide(research(2), None, [], NOW)[0], 'scan')
        self.assertEqual(decide(research(1.999), None, [], NOW)[0], 'publish')


class RunHistoryTests(unittest.TestCase):
    def test_one_page_of_runs_is_read(self):
        runs = [recovery(30), dict(recovery(90), display_title='mr.x engine')]
        calls = []

        def fake(*arguments):
            calls.append(arguments)
            return json.dumps(dict(total_count=4321, workflow_runs=runs))

        with mock.patch.object(watchdog, 'gh', fake):
            self.assertEqual(watchdog.engine_runs(REPO), runs)
        self.assertEqual(calls, [('api', f'repos/{REPO}/actions/workflows/engine.yml/runs?per_page=100')])


class MainTests(unittest.TestCase):
    """main() from end to end with the GitHub CLI and the site replaced; nothing leaves the process."""

    def run_main(self, repository, live, runs=(), arguments=()):
        calls = []

        def fake_gh(*parts):
            calls.append(parts)
            if parts[0] == 'workflow':
                return ''
            self.assertEqual(parts[0], 'api')
            if parts[1] == f'repos/{REPO}/pages':
                return json.dumps(dict(html_url='https://example.github.io/mr-x-job-engine/'))
            if parts[1] == f'repos/{REPO}/actions/workflows/engine.yml/runs?per_page=100':
                return json.dumps(dict(total_count=len(runs), workflow_runs=list(runs)))
            if parts[1] == f'repos/{REPO}/contents/site/data/jobs.json?ref=main':
                return json.dumps(repository)
            raise AssertionError(f'unexpected call: {parts}')

        def fake_urlopen(url, timeout=None):
            self.assertEqual(url, 'https://example.github.io/mr-x-job-engine/data/jobs.json')
            if live is None:
                raise urllib.error.URLError('unreachable')
            return io.BytesIO(json.dumps(live).encode())

        output, stopped = io.StringIO(), None
        with mock.patch.object(watchdog, 'gh', fake_gh), mock.patch.object(watchdog.urllib.request, 'urlopen', fake_urlopen), contextlib.redirect_stdout(output):
            try:
                watchdog.main(['--repo', REPO, *arguments])
            except SystemExit as stop:
                stopped = stop.code
        dispatches = [call for call in calls if call[0] == 'workflow']
        return dispatches, stopped, output.getvalue()

    def setUp(self):
        self.now = dt.datetime.now(dt.timezone.utc)

    def test_stale_research_dispatches_a_scan_and_the_run_passes(self):
        dispatches, stopped, output = self.run_main(research(3, self.now), research(3, self.now))
        self.assertEqual(dispatches, [DISPATCH_SCAN])
        self.assertIsNone(stopped)
        self.assertIn('"action": "scan"', output)
        self.assertIn('Recovery dispatch accepted.', output)

    def test_overdue_research_with_budget_left_dispatches_and_fails_the_run(self):
        dispatches, stopped, output = self.run_main(research(13, self.now), research(13, self.now), used_budget(self.now)[:-1])
        self.assertEqual(dispatches, [DISPATCH_SCAN])
        self.assertIn('Employer research is overdue', stopped)
        self.assertIn('Recovery dispatch accepted.', output)

    def test_overdue_research_with_the_budget_used_fails_the_run_without_a_dispatch(self):
        dispatches, stopped, output = self.run_main(research(13, self.now), research(13, self.now), used_budget(self.now))
        self.assertEqual(dispatches, [])
        self.assertIn('Employer research is overdue', stopped)
        self.assertIn('"action": "alert"', output)

    def test_the_budget_used_on_an_ordinary_day_passes_quietly(self):
        dispatches, stopped, output = self.run_main(research(3, self.now), research(3, self.now), used_budget(self.now))
        self.assertEqual(dispatches, [])
        self.assertIsNone(stopped)
        self.assertIn('"action": "wait"', output)

    def test_current_research_is_left_alone(self):
        current = research(0.5, self.now)
        dispatches, stopped, output = self.run_main(current, dict(current))
        self.assertEqual((dispatches, stopped), ([], None))
        self.assertIn('"action": "healthy"', output)

    def test_committed_research_that_is_not_live_is_republished_without_a_scan(self):
        dispatches, stopped, _ = self.run_main(research(0.5, self.now), research(3, self.now))
        self.assertEqual((dispatches, stopped), ([DISPATCH_PUBLISH], None))
        dispatches, stopped, output = self.run_main(research(0.5, self.now), None)
        self.assertEqual((dispatches, stopped), ([DISPATCH_PUBLISH], None))
        self.assertIn('Live research unavailable: URLError', output)

    def test_a_site_left_twelve_hours_behind_fails_the_run(self):
        dispatches, stopped, _ = self.run_main(research(0.5, self.now), research(13, self.now))
        self.assertEqual(dispatches, [DISPATCH_PUBLISH])
        self.assertIn('Employer research is overdue', stopped)

    def test_an_unreadable_check_time_dispatches_a_scan(self):
        dispatches, stopped, _ = self.run_main({'checkedAt': 'not a date'}, {'checkedAt': 'not a date'})
        self.assertEqual(dispatches, [DISPATCH_SCAN])
        self.assertIn('Employer research is overdue', stopped)

    def test_a_dry_run_never_dispatches(self):
        dispatches, stopped, output = self.run_main(research(3, self.now), research(3, self.now), arguments=['--dry-run'])
        self.assertEqual((dispatches, stopped), ([], None))
        self.assertIn('"action": "scan"', output)

    def test_another_repository_is_refused_before_any_call(self):
        calls = []
        with mock.patch.object(watchdog, 'gh', lambda *parts: calls.append(parts)):
            with self.assertRaises(SystemExit) as stop:
                watchdog.main(['--repo', 'example/another-project'])
        self.assertEqual(stop.exception.code, 'Expected the mr.x engine repository')
        self.assertEqual(calls, [])


if __name__ == '__main__':
    unittest.main()
