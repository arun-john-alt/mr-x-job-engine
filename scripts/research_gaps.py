"""What the hand-written company research is missing. Read-only; run before a research refresh.

Lists listed employers with no profile, profiles of listed employers not reviewed within a number of days,
and news items that have aged out of the published news window.
"""
import argparse
import datetime as dt
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def gaps(research, companies, today, stale_days=14):
    listed = sorted({job['company'] for job in research['jobs'] if job.get('availability') == 'confirmed'})
    profiles = companies['companies']
    window = dt.timedelta(days=companies.get('newsWindowDays', 90))

    # A date that has not come yet is a mistyped one; it must not count as recent.
    def past(stamp):
        try:
            day = dt.date.fromisoformat(stamp)
        except ValueError:
            return None
        return day if day <= today else None

    def reviewed(name):
        return past(str(profiles[name].get('reviewedAt') or companies.get('reviewedAt') or '')[:10])

    def dated(item):
        return past(str(item.get('date', ''))[:10])

    missing = [name for name in listed if name not in profiles]
    stale = [name for name in listed if name in profiles and (reviewed(name) is None or (today - reviewed(name)).days > stale_days)]
    old_news = sorted({name for name, entry in profiles.items() for item in entry.get('news', []) if dated(item) is None or today - dated(item) > window})
    unlisted = sorted(name for name in profiles if name not in listed)
    return dict(listed=len(listed), researched=len(listed) - len(missing), missing=missing, stale=stale, oldNews=old_news, unlisted=unlisted)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--root', type=Path, default=ROOT)
    parser.add_argument('--stale-days', type=int, default=14)
    args = parser.parse_args()
    found = gaps(json.loads((args.root / 'site/data/jobs.json').read_text()), json.loads((args.root / 'site/data/companies.json').read_text()),
                 dt.datetime.now(dt.timezone.utc).date(), args.stale_days)
    print(f"{found['researched']} of {found['listed']} listed employers have a profile.")
    for label, key in [('No profile', 'missing'), (f'Not reviewed in {args.stale_days} days', 'stale'), ('News past its window', 'oldNews'), ('Profile kept, employer not listed now', 'unlisted')]:
        print(f"{label} ({len(found[key])}): {', '.join(found[key]) or 'none'}")
