"""Supplemental recovery with a rolling budget separate from operator dispatches."""
import argparse
import datetime as dt
import json
import re
import subprocess
import urllib.error
import urllib.request

ACTIVE = {'queued', 'in_progress', 'pending', 'waiting', 'requested'}


def timestamp(stamp):
    parsed = dt.datetime.fromisoformat(stamp.replace('Z', '+00:00'))
    return parsed if parsed.tzinfo else None


def decide(repository, live, runs, now):
    if any(run['status'] in ACTIVE for run in runs):
        return 'wait', 'Engine already active; no duplicate dispatch.'
    recovery = [run for run in runs if run.get('display_title', '').startswith('Recovery ·') and 0 <= (now - timestamp(run['created_at'])).total_seconds() < 86400]
    last = timestamp(repository['checkedAt']) if repository.get('checkedAt') else None
    due = not last or not 0 <= (now - last).total_seconds() < 2 * 3600
    needed = 'scan' if due else 'publish' if repository != live else None
    if needed:
        if len(recovery) >= 3:
            return 'alert', 'Three recovery attempts in 24 hours; budget preserved.'
        if any((now - timestamp(run['created_at'])).total_seconds() < 25 * 60 for run in recovery):
            return 'wait', 'Recovery cooldown: 25 minutes.'
        return needed, 'Employer discovery is stale or missing.' if needed == 'scan' else 'Publish committed evidence without another scan.'
    return 'healthy', 'Live research matches the repository and is current.'


def gh(*arguments):
    return subprocess.check_output(['gh', *arguments], text=True, timeout=35)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--repo', required=True)
    parser.add_argument('--dry-run', action='store_true')
    args = parser.parse_args()
    if not re.fullmatch(r'[A-Za-z0-9_.-]+/mr-x-job-engine', args.repo):
        raise SystemExit('Expected the mr.x engine repository')
    repository = json.loads(gh('api', f'repos/{args.repo}/contents/site/data/jobs.json?ref=main', '-H', 'Accept: application/vnd.github.raw+json'))
    history = json.loads(gh('api', '--paginate', '--slurp', f'repos/{args.repo}/actions/workflows/engine.yml/runs?per_page=100'))
    runs = [run for page in history for run in page['workflow_runs']]
    pages = json.loads(gh('api', f'repos/{args.repo}/pages'))
    if not re.fullmatch(r'https://[A-Za-z0-9_.-]+\.github\.io/mr-x-job-engine/', pages['html_url']):
        raise SystemExit('Unexpected Pages URL')
    try:
        with urllib.request.urlopen(pages['html_url'] + 'data/jobs.json', timeout=20) as response:
            live = json.load(response)
    except (urllib.error.URLError, ValueError, TimeoutError) as error:
        print('Live research unavailable:', type(error).__name__)
        live = None
    action, reason = decide(repository, live, runs, dt.datetime.now(dt.timezone.utc))
    print(json.dumps(dict(action=action, reason=reason)))
    if not args.dry_run and action in ('scan', 'publish'):
        gh('workflow', 'run', 'engine.yml', '--repo', args.repo, '-f', f'scan={str(action == "scan").lower()}', '-f', 'recovery=true')
        print('Recovery dispatch accepted.')
    if action == 'alert':
        raise SystemExit(1)


if __name__ == '__main__':
    main()
