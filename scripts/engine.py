"""Read public employer vacancies and compare them with the anonymous CV profile."""
import argparse
import datetime as dt
import hashlib
import json
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from zoneinfo import ZoneInfo

try:
    from scripts import connectors, network
except ModuleNotFoundError:
    import connectors, network

ROOT = Path(__file__).resolve().parents[1]
IST = ZoneInfo('Asia/Kolkata')
ROLE = re.compile(r'\bmarketing\b|\bgrowth\b|\bdemand generation\b|\bpaid (?:media|social|acquisition)\b|\bacquisition\b|\bseo\b|\bsem\b|\bppc\b|\blifecycle\b|\bcmo\b', re.I)
SENIORITY = re.compile(r'\bmanager\b|\bdirector\b|\bhead\b|\bvp\b|vice president|chief marketing|\bcmo\b', re.I)
JUNIOR = re.compile(r'\bintern(?:ship)?\b|\btrainee\b|\bjunior\b|\bentry.level|\bgraduate\b', re.I)


def timestamp(stamp):
    try:
        parsed = dt.datetime.fromisoformat(stamp.replace('Z', '+00:00'))
        return parsed if parsed.tzinfo else None
    except (ValueError, AttributeError):
        return None


def is_fresh(job, now):
    checked = timestamp(job.get('lastConfirmedOpenAt'))
    return bool(checked and 0 <= (now - checked).total_seconds() < 48 * 3600)


def contains(text, phrase):
    return bool(re.search(r'(?<!\w)' + re.escape(phrase) + r'(?!\w)', text, re.I))


def eligible(title, location, description, profile):
    if (not ROLE.search(title) or not SENIORITY.search(title) or JUNIOR.search(title)
            or re.search(r'\bassistant\b|\bproduct\s+(?:manager|management)\b', title, re.I)):
        return False
    if re.search(r'\b(?:sales|engineering|developer|recruitment|recruiting|talent|customer success|client|account (?:manager|executive)|business development|partnerships?)\b', title, re.I) and not re.search(r'marketing|demand|paid media', title, re.I):
        return False
    local_cities = [city for city in profile['locations'] if city != 'Fully remote India']
    if any(contains(location, city) or city == 'Bengaluru' and contains(location, 'Bangalore') for city in local_cities):
        return True
    if 'Fully remote India' not in profile['locations']:
        return False
    if not re.search(r'india', location, re.I) or not re.search(r'remote', location, re.I):
        return False
    if re.search(r'\bhybrid\b|\bon.?site\b|\brelocat', location, re.I):
        return False
    return not re.search(r'(?:must|only|required to|need to).{0,45}(?:reside|relocat|office)|(?:hybrid|onsite)\s+(?:role|position)', description, re.I)



def international_eligible(title, location, description, remote, profile):
    # Manager level and role family stay identical; only geography expands.
    if not eligible(title, 'Chennai', description, profile) or not remote:
        return False
    if re.search(r'\bhybrid\b|\bon.?site\b', location, re.I):
        return False
    scope = bool(re.search(r'worldwide|\bglobal\b|anywhere|\bAPAC\b|Asia.Pacific', location, re.I))
    if not scope:
        return False
    # A global company or a regional remit does not override a residency restriction.
    restriction = r'(?:must|only|restricted to|required to|need to|position (?:is )?based|role (?:is )?based).{0,70}(?:reside|resident|located|based|authoriz|citizen|United States|\bUSA?\b|Canada|United Kingdom|Europe|Singapore|Australia)'
    if re.search(restriction, description, re.I):
        return False
    if re.search(r'(?:this (?:role|position)|(?:applicants?|candidates?) (?:must|are required to|need to)).{0,55}(?:located|based|reside|authorized).{0,45}(?:United States|U\.S\.|United Kingdom|Canada|Australia|Singapore|Europe)', description, re.I):
        return False
    if re.search(r'(?:not (?:available|open)|cannot (?:hire|employ)|excluding).{0,30}India', description, re.I):
        return False
    return True


def search_lane(posting, profile):
    if re.search(r'\b(?:sales|engineering|recruiting|talent|human resources)\b',posting.get('department',''),re.I) and not re.search(r'marketing|demand generation|paid media|ppc|seo',posting['title'],re.I):
        return None
    if re.search(r'\b(?:regional|enterprise|account|commercial)\b',posting['title'],re.I) and not re.search(r'marketing|demand generation|paid media|ppc|seo',posting['title'],re.I):
        return None
    if eligible(posting['title'], posting['location'], posting['description'], profile):
        return 'primary'
    if international_eligible(posting['title'], posting['location'], posting['description'], posting.get('remote',False), profile):
        return 'international'
    return None


LEVEL_WORDS = re.compile(r'\b(?:senior|sr|associate|staff|principal|lead|manager|head|of|director|vp|vice president|chief|officer|cmo|regional|india|apac|global|and|&)\b', re.I)


def title_core(title):
    """Title with seniority, geography and punctuation removed: 'Head of Marketing - India' -> 'marketing'."""
    return ' '.join(LEVEL_WORDS.sub(' ', re.sub(r'[^\w&]+', ' ', title.replace('E-mail', 'email').replace('e-mail', 'email'))).split()).lower()


def focus_terms(profile):
    """Specialisations named in the confirmed role focus, e.g. 'growth marketing' and its lead word 'growth'."""
    terms = set()
    for role in profile['roleFocus']:
        core = title_core(role)
        if core and core != 'marketing':
            terms.update({core, core.split()[0]})
    return sorted(terms, key=len, reverse=True)


def role_alignment(title, profile):
    """Title closeness to the confirmed focus. Off-focus specialisms are downranked, never excluded."""
    core = title_core(title)
    acquisition = profile['responsibilities'].get('Paid acquisition', []) + profile['responsibilities'].get('Organic acquisition', [])
    hit = next((term for term in focus_terms(profile) + acquisition if contains(core, term)), None)
    if hit:
        return 15, f'Title names a core focus area ({hit})'
    if core in ('marketing', ''):
        return 12, 'General marketing leadership title; confirm the paid, growth or demand scope'
    adjacent = next((term for terms in profile['responsibilities'].values() for term in terms if contains(core, term)), None)
    if adjacent:
        return 9, f'Adjacent specialism in the title ({adjacent})'
    return 5, 'Title specialism (for example product, field, content or partner marketing) differs from the growth, demand and performance focus'


def assess(posting, profile):
    description = posting['description']
    international = posting.get('lane') == 'international'
    if len(description.split()) < 100:
        return None
    matched = {label: [term for term in terms if contains(description, term)] for label, terms in profile['responsibilities'].items()}
    matched = {label: terms for label, terms in matched.items() if terms}
    if not matched:
        return None
    tools = [label for label, terms in profile['tools'].items() if any(contains(description, term) for term in terms)]
    sentences = re.split(r'(?<=[.!?])\s+|[\n;]', description)
    requirements = []
    for tool in profile['unconfirmedTools']:
        for sentence in sentences:
            if not contains(sentence, tool):
                continue
            if re.search(r'not required|nice.to.have|preferred|a plus|bonus|optional', sentence, re.I):
                continue
            if not re.search(r'requir|must|proficien|hands.on|experience (?:with|in|using)|expertise', sentence, re.I):
                continue
            accepted_alternative = re.search(r'\bor\b', sentence, re.I) and any(contains(sentence, term) for terms in profile['tools'].values() for term in terms)
            if not accepted_alternative:
                requirements.append(tool + ' experience is not established by the CV')
                break
    years = [int(match) for match in re.findall(r'(\d{1,2})\s*(?:\+|(?:[-–]|to)\s*\d+)?\s*years?\s*(?:of\s+)?(?:relevant\s+|professional\s+|digital marketing\s+|marketing\s+)?experience', description, re.I)]
    years += [int(match) for match in re.findall(r'(\d{1,2})\s*(?:\+|(?:[-–]|to)\s*\d+)?\s*years?\s+(?:in|of)\s+(?:inbound|marketing|demand generation|growth marketing|paid media|B2B SaaS)',description,re.I)]
    minimum = max(years, default=0)
    if minimum > profile['experienceYears']:
        requirements.append(f'Advertised {minimum}+ years exceeds the {profile["experienceYears"]} years documented through {profile["profileAsOf"]}; later experience needs confirmation')
    has_leadership = bool(re.search(r'lead.{0,20}team|manage.{0,20}team|people management|direct reports|mentor', description, re.I))
    if not has_leadership:
        requirements.append('People-management responsibility is not established in this description')
    is_adjacent_level = not bool(SENIORITY.search(posting['title']))
    if is_adjacent_level:
        requirements.append('Analyst/associate title may be below the confirmed manager-level scope')
    if re.search(r'independent contractor|contractor engagement', description, re.I):
        requirements.append('Independent-contractor engagement is stated; employment terms and benefits need confirmation')
    if international:
        requirements.append('Worldwide/APAC remote scope is stated; confirm India engagement, working hours and location-specific pay before pursuing')
    industry = bool(re.search(r'\bsaas\b|software.{0,25}platform|b2b.{0,25}(?:software|technology)|cloud.{0,15}(?:platform|software)', description, re.I))
    alignment, alignment_evidence = role_alignment(posting['title'], profile)
    categories = [
        dict(name='Responsibilities', weight=30, points=round(30 * len(matched) / len(profile['responsibilities'])), evidence=', '.join(matched)),
        dict(name='Role alignment', weight=15, points=alignment, evidence=alignment_evidence),
        dict(name='Tools and analysis', weight=15, points=max(0, min(15, len(tools) * 4) - min(6, len(requirements) * 2)), evidence=', '.join(tools) or 'No named tool overlap established'),
        dict(name='Experience and scope', weight=20, points=max(3, 18 - max(0, minimum - profile['experienceYears']) * 3 - (0 if has_leadership else 3) - (5 if is_adjacent_level else 0)), evidence=f'{profile["experienceYears"]} documented years through {profile["profileAsOf"]}; manager-equivalent scope confirmed; employer minimum: {minimum or "not stated"}'),
        dict(name='Industry', weight=10, points=10 if industry else 3, evidence='SaaS/software context in the description' if industry else 'Product/SaaS context needs confirmation'),
        dict(name='Location', weight=10, points=8 if international else 10, evidence=posting['location']),
    ]
    return dict(total=sum(category['points'] for category in categories), categories=categories, supported=list(matched) + tools, gaps=list(dict.fromkeys(requirements)), salary='Not verified; target not set' if profile['minimumTotalCtcLpa'] is None else 'Annual total CTC not verified')


def reconcile(previous, confirmed, now):
    merged = {job['url']: job for job in previous}
    for job in merged.values():
        job['refreshState'] = 'Not returned in this scan; closure unconfirmed'
    for job in confirmed:
        merged[job['url']] = job
    for job in merged.values():
        job['availability'] = 'confirmed' if is_fresh(job, now) else 'unconfirmed'
    return sorted(merged.values(), key=lambda job: (-job['fit']['total'], job['company'], job['title']))


def collect(board, profile):
    cfg = dict(allowedHosts=list(connectors.API_HOSTS | connectors.JOB_HOSTS), requestDelaySeconds=0.3, maxPageFetches=25, maxResponseBytes=24_000_000 if board['slug']=='openai' else 12_000_000)
    if board.get('host'):
        cfg['allowedHosts'].append(board['host'])
    return connectors.safe_collect(board, cfg, network)


def scan(root=ROOT):
    profile = json.loads((root / 'config/profile.json').read_text())
    boards = json.loads((root / 'config/sources.json').read_text())['boards']
    network.is_relevant = lambda title, location, description: eligible(title, location, description, profile) or international_eligible(title, location, description, bool(re.search(r'remote',location,re.I)), profile)
    connectors.relevant = lambda posting, _: search_lane(posting, profile) is not None
    path = root / 'site/data/jobs.json'
    previous = json.loads(path.read_text()) if path.exists() else dict(jobs=[], observations=[])
    now = dt.datetime.now(dt.timezone.utc)
    stamp = now.isoformat(timespec='seconds')
    configuration_hash = hashlib.sha256(json.dumps([profile, boards, 'role-alignment-v11'], sort_keys=True).encode()).hexdigest()
    last = timestamp(previous.get('checkedAt'))
    if last and previous.get('configurationHash') == configuration_hash and 0 <= (now - last).total_seconds() < 25 * 60:
        print('Employer scan cooldown: existing evidence retained.')
        return previous
    confirmed, sources = [], []
    with ThreadPoolExecutor(max_workers=4) as pool:
        batches = list(pool.map(lambda board: collect(board, profile), boards))
    for board, raw, selected, status in batches:
        sources.append(dict(company=board['company'], kind=board['kind'], slug=board['slug'], status=status, examined=len(raw), relevant=len(selected), checkedAt=stamp))
        for posting in selected:
            posting['lane'] = search_lane(posting, profile)
            fit = assess(posting, profile)
            if fit is None:
                continue
            confirmed.append(dict(id=hashlib.sha256(posting['url'].encode()).hexdigest()[:16], company=posting['company'], lane=posting['lane'], remote=posting['remote'], title=posting['title'], location=posting['location'], url=posting['url'], sourceUrl=posting['api'], descriptionHash=hashlib.sha256(posting['description'].encode()).hexdigest(), excerpt=' '.join(network.plain(posting['description']).split()[:80]), fit=fit, compensation=dict(posting.get('compensation',dict(pay=[],equity=[])),checkedAt=stamp), lastConfirmedOpenAt=stamp, refreshState='Exact employer application evidence checked', publishedAt=posting['posted'], **({'employerDescription': posting['employerDescription']} if posting.get('employerDescription') else {})))
    # Search-scope changes remove excluded roles from results, without declaring closure.
    in_scope = [job for job in previous.get('jobs', []) if search_lane(dict(job, description=job.get('excerpt','')), profile) == job.get('lane','primary')]
    jobs = reconcile(in_scope, confirmed, now)
    count = sum(job['availability'] == 'confirmed' and job.get('lane','primary') == 'primary' for job in jobs)
    international_count = sum(job['availability'] == 'confirmed' and job.get('lane') == 'international' for job in jobs)
    observations = [sample for sample in previous.get('observations', []) if timestamp(sample['checkedAt']) and 0 <= (now - timestamp(sample['checkedAt'])).total_seconds() < 7 * 86400]
    failures = sum(source['status'] not in ('Complete', 'Search complete') for source in sources)
    observations.append(dict(checkedAt=stamp, confirmed=count, internationalConfirmed=international_count, sourceFailures=failures))
    report = dict(schemaVersion=1, candidate='mr.x', checkedAt=stamp, configurationHash=configuration_hash, profile=profile, jobs=jobs, sources=sources, observations=observations, confirmedCount=count, internationalConfirmedCount=international_count, paidSearchCalls=0, scanDateIst=now.astimezone(IST).date().isoformat())
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n')
    print(f'{count} primary and {international_count} global remote employer-confirmed roles; {failures} incomplete sources. No paid search used.')
    return report


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--root', type=Path, default=ROOT)
    scan(parser.parse_args().root)
