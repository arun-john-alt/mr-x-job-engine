"""Build an allowlisted static site without candidate contact or resume files."""
import hashlib
import json
import re
import shutil
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
ALLOWED = {'index.html', 'styles.css', 'app.js', 'model.js', 'reader.js', 'map.js', 'motion.js', 'field3d.js', 'favicon.svg', 'fonts/archivo.woff2', 'fonts/archivo-ext.woff2', 'fonts/Archivo-OFL.txt', 'data/jobs.json', 'data/companies.json', 'data/descriptions.json'}
LOGO = re.compile(r'logos/[a-z0-9-]+\.png')
BLOCKED = {'email', 'phone', 'resume', 'master', 'contact', 'currentCtcLpa', 'employmentHistory', 'education', 'privateNotes'}
# The profile fields that are published. A new field has to be added here on purpose before it can reach the site.
PROFILE = {'name', 'profileAsOf', 'experienceYears', 'roleFocus', 'locations', 'locationPreferenceConfirmed', 'minimumTotalCtcLpa', 'employerPreference', 'responsibilities', 'tools', 'unconfirmedTools', 'disclosure', 'leadershipLevel', 'minimumRoleLevel', 'marketExperience', 'marketsConfirmed', 'includeIndividualContributors'}
CONTACT = re.compile(r'[\w.+-]+@[\w-]+\.[A-Za-z]{2,}|(?<![\d.])\+?\d[\d\s().-]{8,}\d(?![\d.])')


def validate(payload):
    if payload.get('candidate') != 'mr.x' or payload.get('profile', {}).get('name') != 'mr.x':
        raise ValueError('Only the candidate alias may be published')
    if payload.get('schemaVersion') != 1:
        raise ValueError('Unexpected dataset schema')

    def check(node):
        if isinstance(node, dict):
            if BLOCKED.intersection(node):
                raise ValueError('Private fields cannot enter the public build')
            for child in node.values():
                check(child)
        elif isinstance(node, list):
            for child in node:
                check(child)

    check(payload)
    profile = payload.get('profile', {})
    if set(profile) - PROFILE:
        raise ValueError('Unlisted profile fields cannot enter the public build')

    def strings(node):
        if isinstance(node, str):
            yield node
        elif isinstance(node, dict):
            for key, child in node.items():
                yield str(key)
                yield from strings(child)
        elif isinstance(node, list):
            for child in node:
                yield from strings(child)

    if any(CONTACT.search(text) for text in strings(profile)):
        raise ValueError('The public profile cannot carry contact details')
    for job in payload['jobs']:
        url = urlsplit(job['url'])
        hosts = {'jobs.ashbyhq.com', 'jobs.lever.co', 'jobs.smartrecruiters.com', 'job-boards.greenhouse.io', 'job-boards.eu.greenhouse.io', 'boards.greenhouse.io', 'careers.kula.ai', 'apply.workable.com'}
        if url.scheme != 'https' or url.username or url.password or url.port not in (None, 443) or not (url.hostname in hosts or re.fullmatch(r'[a-z0-9-]+\.wd\d+\.myworkdayjobs\.com', url.hostname or '')):
            raise ValueError('Unapproved application URL')
        if sum(category['points'] for category in job['fit']['categories']) != job['fit']['total']:
            raise ValueError('Match components do not add up')
        for category in job['fit']['categories']:
            if not 0 <= category['points'] <= category['weight']:
                raise ValueError('Invalid match component')


def validate_companies(payload):
    if payload.get('schemaVersion') != 1 or not payload.get('reviewedAt') or not isinstance(payload.get('companies'), dict):
        raise ValueError('Unexpected company research schema')
    for company in payload['companies'].values():
        if {fact['label'] for fact in company['facts']} != {'Product scope','Revenue','Funding','Business growth','Employee sentiment','Layoffs'}:
            raise ValueError('Incomplete company research')
        for fact in company['facts']:
            if fact['status'] not in ('Not verified',) and not fact['sources']:
                raise ValueError('Company claims need sources')
        urls = [source['url'] for fact in company['facts'] for source in fact['sources']] + [item['url'] for item in company['news']]
        for value in urls:
            url = urlsplit(value)
            if url.scheme != 'https' or not url.hostname or url.username or url.password or url.port not in (None,443):
                raise ValueError('Unsafe research source URL')


def validate_descriptions(payload, jobs):
    """Employer text captured at scan time: one entry per role that says it has one, and nothing else."""
    if payload.get('schemaVersion') != 1 or not isinstance(payload.get('descriptions'), dict):
        raise ValueError('Unexpected description schema')
    expected = {job['id'] for job in jobs if job.get('capturedDescription')}
    if set(payload['descriptions']) != expected:
        raise ValueError('Captured descriptions must match the roles that reference them')
    for entry in payload['descriptions'].values():
        if set(entry) != {'html', 'plain', 'facts'} or not isinstance(entry['html'], str) or not isinstance(entry['plain'], str):
            raise ValueError('Unexpected captured description')


def validate_logos(source, actual):
    """Logos must be small PNGs listed in logos/index.json; nothing else may enter logos/."""
    index = json.loads((source / 'logos/index.json').read_text())
    listed = {'logos/' + name for name in index.values()}
    files = {path for path in actual if path.startswith('logos/') and path != 'logos/index.json'}
    if files != listed or not all(LOGO.fullmatch(path) for path in files):
        raise ValueError('Logo files must match logos/index.json')
    for path in files:
        blob = (source / path).read_bytes()
        if blob[:8] != b'\x89PNG\r\n\x1a\n' or len(blob) > 100_000:
            raise ValueError('Logos must be PNG files under 100 KB')
    return files


# What the page reads, and nothing else. A field the scripts start to use has to be added here; tests/test_build.py
# compares these lists with the scripts, so a forgotten one fails there instead of going missing on the site.
PAGE_FIELDS = {
    'research': ('schemaVersion', 'candidate', 'checkedAt'),
    'profile': ('name', 'minimumRoleLevel', 'experienceYears', 'profileAsOf', 'locations', 'marketExperience', 'employerPreference', 'minimumTotalCtcLpa', 'responsibilities', 'tools'),
    'job': ('id', 'title', 'company', 'location', 'url', 'sourceUrl', 'lane', 'publishedAt', 'lastConfirmedOpenAt', 'refreshState', 'capturedDescription'),
    'fit': ('total', 'supported', 'gaps', 'categories'),
    'source': ('company', 'status', 'checkedAt', 'examined', 'relevant'),
}


def page_payload(research):
    """The scan's dataset cut down to what the page draws: about a third of the download."""
    def keep(node, name):
        return {field: node[field] for field in PAGE_FIELDS[name] if field in node}

    def role(job):
        slim = {**keep(job, 'job'), 'fit': keep(job['fit'], 'fit')}
        terms = job.get('compensation')
        if terms:
            slim['compensation'] = {'pay': terms.get('pay', []), 'equity': [{'label': item['label']} for item in terms.get('equity', [])]}
        return slim

    return {**keep(research, 'research'), 'profile': keep(research['profile'], 'profile'), 'jobs': [role(job) for job in research['jobs']],
            'sources': [keep(source, 'source') for source in research['sources']],
            # The page works out how often employers are checked from the times of past checks.
            'observations': [{'checkedAt': sample['checkedAt']} for sample in research.get('observations', [])]}


def compact(payload):
    return json.dumps(payload, ensure_ascii=False, separators=(',', ':'))


def replace_once(text, old, new, where):
    if text.count(old) != 1:
        raise ValueError(f'{where} must contain {old} exactly once')
    return text.replace(old, new)


def build(source=ROOT / 'site', target=ROOT / 'dist'):
    actual = {path.relative_to(source).as_posix() for path in source.rglob('*') if path.is_file()}
    logos = validate_logos(source, actual)
    if actual != ALLOWED | logos | {'logos/index.json'} or any(path.is_symlink() for path in source.rglob('*')):
        raise ValueError('Unexpected or missing public files')
    research = json.loads((source / 'data/jobs.json').read_text())
    validate(research)
    validate_descriptions(json.loads((source / 'data/descriptions.json').read_text()), research['jobs'])
    validate_companies(json.loads((source / 'data/companies.json').read_text()))
    for path in source.rglob('*'):
        if path.is_file() and path.suffix not in ('.png', '.woff2') and re.search(r'gh[pousr]_[A-Za-z0-9]{20,}|-----BEGIN .*PRIVATE KEY', path.read_text()):
            raise ValueError('Credential-like text in public output')
    if target.exists():
        shutil.rmtree(target)
    shutil.copytree(source, target)
    # Imported modules also need stable content versions.
    # The page preloads the same versioned addresses, so each module is downloaded once.
    app = (target / 'app.js').read_text()
    index = (target / 'index.html').read_text()
    # The published page reads its own smaller file. data/jobs.json stays exactly as the scan wrote it: the watchdog
    # compares it with the repository, and the next scan reads it.
    (target / 'data/roles.json').write_text(compact(page_payload(research)))
    app = replace_once(app, "'data/jobs.json'", "'data/roles.json'", 'app.js')
    index = replace_once(index, '<link rel="preload" as="fetch" crossorigin href="data/jobs.json">', '<link rel="preload" as="fetch" crossorigin href="data/roles.json">', 'index.html')
    for name in ['data/companies.json', 'data/descriptions.json', 'logos/index.json']:
        (target / name).write_text(compact(json.loads((target / name).read_text())))
    for module in ['model.js','reader.js','map.js','motion.js','field3d.js']:
        version = hashlib.sha256((target / module).read_bytes()).hexdigest()[:12]
        specifier, preload = f"'./{module}'", f'<link rel="modulepreload" href="{module}">'
        if app.count(specifier) != 1 or index.count(preload) != 1:
            raise ValueError(f'{module} must be imported once by app.js and preloaded once by index.html')
        app = app.replace(specifier, f"'./{module}?v={version}'")
        index = index.replace(preload, f'<link rel="modulepreload" href="{module}?v={version}">')
    (target / 'app.js').write_text(app)
    # Changed assets receive new URLs so browser caches cannot retain old copy.
    for filename, attribute in [('app.js', 'src'), ('styles.css', 'href')]:
        version = hashlib.sha256((target / filename).read_bytes()).hexdigest()[:12]
        index = index.replace(f'{attribute}="{filename}"', f'{attribute}="{filename}?v={version}"')
    (target / 'index.html').write_text(index)
    (target / '.nojekyll').write_text('')
    print('Public allowlist, alias and private-field checks passed. Built dist/.')


if __name__ == '__main__':
    build()
