"""Supplemental recovery with a rolling budget separate from operator dispatches."""
import argparse
import datetime as dt
import json
import re
import subprocess
import urllib.error
import urllib.request

ACTIVE = {'queued', 'in_progress', 'pending', 'waiting', 'requested'}
STALE_AFTER = 2 * 3600   # a recovery scan is due once the committed check is this old
ALERT_AFTER = 12 * 3600  # older than an ordinary day produces; the run fails for this and for nothing else
BUDGET = 8               # recovery dispatches in a rolling 24 hours
COOLDOWN = 25 * 60       # between two recovery dispatches
ACTIVE_FOR = 6 * 3600    # the longest a job can run; an older run still marked active is stuck


def timestamp(stamp):
    """A zone-aware time, or None for anything that cannot be read as one."""
    try:
        parsed = dt.datetime.fromisoformat(stamp.replace('Z', '+00:00'))
    except (AttributeError, TypeError, ValueError):
        return None
    return parsed if parsed.tzinfo else None


def age(stamp, now):
    """Seconds since the stamp, negative when it lies in the future; None when it is missing or unreadable."""
    moment = timestamp(stamp)
    return (now - moment).total_seconds() if moment else None


def overdue(repository, live, now):
    """Whether the committed check, or the published one when it could be read, is older than ALERT_AFTER or has no readable time."""
    stamps = [repository.get('checkedAt')] + ([live.get('checkedAt')] if isinstance(live, dict) else [])
    return any(seconds is None or seconds >= ALERT_AFTER for seconds in (age(stamp, now) for stamp in stamps))


def decide(repository, live, runs, now):
    # A run left queued or waiting for longer than a job can last is stuck, and must not block recovery for ever.
    if any(run['status'] in ACTIVE and (age(run.get('created_at'), now) is None or age(run.get('created_at'), now) < ACTIVE_FOR) for run in runs):
        return 'wait', 'Engine already active; no duplicate dispatch.'
    attempts = (age(run.get('created_at'), now) for run in runs if run.get('display_title', '').startswith('Recovery ·'))
    recovery = [seconds for seconds in attempts if seconds is not None and 0 <= seconds < 86400]
    checked = age(repository.get('checkedAt'), now)
    # A check time that is missing, unreadable or in the future is treated as stale.
    due = checked is None or not 0 <= checked < STALE_AFTER
    needed = 'scan' if due else 'publish' if repository != live else None
    if needed:
        if len(recovery) >= BUDGET:
            if overdue(repository, live, now):
                return 'alert', f'Research is more than {ALERT_AFTER // 3600} hours old and the {BUDGET} recovery attempts of the last 24 hours are used.'
            return 'wait', f'{BUDGET} recovery attempts in 24 hours; research is not yet {ALERT_AFTER // 3600} hours old.'
        if any(seconds < COOLDOWN for seconds in recovery):
            return 'wait', 'Recovery cooldown: 25 minutes.'
        return needed, 'Employer discovery is stale or missing.' if needed == 'scan' else 'Publish committed evidence without another scan.'
    return 'healthy', 'Live research matches the repository and is current.'


def gh(*arguments):
    return subprocess.check_output(['gh', *arguments], text=True, timeout=35)


def engine_runs(repo):
    """The newest page of engine runs. Only active runs and the last 24 hours are used, and 100 runs reach well past a day."""
    return json.loads(gh('api', f'repos/{repo}/actions/workflows/engine.yml/runs?per_page=100'))['workflow_runs']


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument('--repo', required=True)
    parser.add_argument('--dry-run', action='store_true')
    args = parser.parse_args(argv)
    if not re.fullmatch(r'[A-Za-z0-9_.-]+/mr-x-job-engine', args.repo):
        raise SystemExit('Expected the mr.x engine repository')
    repository = json.loads(gh('api', f'repos/{args.repo}/contents/site/data/jobs.json?ref=main', '-H', 'Accept: application/vnd.github.raw+json'))
    runs = engine_runs(args.repo)
    pages = json.loads(gh('api', f'repos/{args.repo}/pages'))
    if not re.fullmatch(r'https://[A-Za-z0-9_.-]+\.github\.io/mr-x-job-engine/', pages['html_url']):
        raise SystemExit('Unexpected Pages URL')
    try:
        with urllib.request.urlopen(pages['html_url'] + 'data/jobs.json', timeout=20) as response:
            live = json.load(response)
    except (urllib.error.URLError, ValueError, TimeoutError) as error:
        print('Live research unavailable:', type(error).__name__)
        live = None
    now = dt.datetime.now(dt.timezone.utc)
    action, reason = decide(repository, live, runs, now)
    print(json.dumps(dict(action=action, reason=reason)))
    if not args.dry_run and action in ('scan', 'publish'):
        gh('workflow', 'run', 'engine.yml', '--repo', args.repo, '-f', f'scan={str(action == "scan").lower()}', '-f', 'recovery=true')
        print('Recovery dispatch accepted.')
    # The run fails for one reason only: research that is overdue, whether or not a recovery could still be dispatched.
    if action == 'alert' or overdue(repository, live, now):
        published = live.get('checkedAt') if isinstance(live, dict) else 'unavailable'
        raise SystemExit(f'Employer research is overdue: committed check {repository.get("checkedAt")}, published check {published}.')


if __name__ == '__main__':
    main()
