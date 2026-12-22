"""Read public employer career-search data. Robots rules apply; no application submission."""
import datetime as dt
import json
import re
import threading
import time
import urllib.parse
import urllib.robotparser

def parts(url):
    try:
        u=urllib.parse.urlsplit(url)
        port=u.port
    except (ValueError,TypeError):return None
    if u.scheme!='https' or not re.fullmatch(r'[a-z0-9-]+\.wd\d+\.myworkdayjobs\.com',u.hostname or '') or u.username or u.password or port not in (None,443):return None
    path=u.path.strip('/').split('/')
    if path and re.fullmatch(r'[a-z]{2}-[a-z]{2}',path[0],re.I):path=path[1:]
    if len(path)<3 or path[1]!='job' or path[-1]=='apply':return None
    return u.hostname,path[0],'/'+ '/'.join(path[1:])

def endpoint(url,tenant=None):
    p=parts(url)
    if not p:return None
    host,site,path=p
    return f'https://{host}/wday/cxs/{tenant or host.split(".")[0]}/{site}{path}'

def read(fetcher,url,payload=None):
    if not fetcher.allowed(url):return None,'Robots disallow or unavailable'
    text,status=fetcher.request(url,headers={'Accept':'application/json','Content-Type':'application/json'},payload=payload)
    if not text:return None,status
    try:return json.loads(text),status
    except ValueError:return None,'Invalid career JSON'

def check(job,fetcher,scan):
    url=endpoint(job['applyUrl'])
    if not url:return None
    blob,status=read(fetcher,url)
    if not isinstance(blob,dict):return 'unconfirmed','Employer career data unavailable: '+status,url
    info=blob.get('jobPostingInfo') or {}
    if not info or parts(info.get('externalUrl',''))!=parts(job['applyUrl']):return 'unconfirmed','Exact employer vacancy identity could not be established',url
    if job.get('requisition') and info.get('jobReqId')!=job['requisition']:return 'unconfirmed','Employer requisition does not match the stored record',url
    if info.get('canApply') is False or info.get('posted') is False:return 'closed','Employer explicitly marks this vacancy non-applicable or unpublished',url
    if info.get('endDate') and info['endDate'][:10]<dt.datetime.now(dt.timezone(dt.timedelta(hours=5,minutes=30))).date().isoformat():return 'closed','Employer application deadline passed',url
    if info.get('canApply') is True and info.get('posted') is True:return 'open','Exact employer career record explicitly permits applications',url
    return 'unconfirmed','Employer did not establish that applications are accepted',url

# Workday limits requests per caller across every employer it hosts, so all reads share one pace and one time budget.
PACE = 2.0
RETRY_WAITS = (6, 15)
DEFERRED = 'Deferred to the next scan; absence is not closure'
LIMITED = 'Rate limited; absence is not closure'
PARTIAL = 'Partial career search; absence is not closure'
PLACES = ('Bengaluru', 'Bangalore', 'Chennai', 'India remote')
_gate = threading.Lock()
_state = {'last': 0.0, 'deadline': None}


def budget(seconds):
    """Give this scan's Workday reads a time allowance; boards past it wait for the next scan."""
    _state['deadline'] = time.monotonic() + seconds if seconds else None


def out_of_time():
    return _state['deadline'] is not None and time.monotonic() > _state['deadline']


def spaced(action):
    """Run one request no sooner than PACE seconds after the previous Workday request."""
    with _gate:
        gap = PACE - (time.monotonic() - _state['last'])
        if gap > 0:
            time.sleep(gap)
        try:
            return action()
        finally:
            _state['last'] = time.monotonic()


def robots(fetcher, url):
    """True or False from the site's robots rules; None when the rules could not be read because of rate limiting."""
    cache = getattr(fetcher, 'robot_cache', None)
    if cache is None:
        return fetcher.allowed(url)
    target = urllib.parse.urlsplit(url)
    base = target.scheme + '://' + target.netloc
    if base not in cache:
        text, status = None, ''
        for wait in (0,) + RETRY_WAITS:
            if wait:
                time.sleep(wait)
            text, status = spaced(lambda: fetcher.request(base + '/robots.txt'))
            if status != 'HTTP 429':
                break
        if status == 'HTTP 429':
            return None
        if status == 'HTTP 404':
            cache[base] = True
        elif text is None:
            cache[base] = False
        else:
            parser = urllib.robotparser.RobotFileParser()
            parser.set_url(base + '/robots.txt')
            parser.parse(text.splitlines())
            cache[base] = parser
    return fetcher.allowed(url)


def paced(fetcher, url, payload=None):
    """One request, spaced from the previous one, and repeated when the service answers 429."""
    permitted = robots(fetcher, url)
    if permitted is None:
        return None, 'HTTP 429'
    if not permitted:
        return None, 'Robots disallow or unavailable'
    blob, status = None, ''
    for wait in (0,) + RETRY_WAITS:
        if wait:
            time.sleep(wait)
        blob, status = spaced(lambda: read(fetcher, url, payload))
        if status != 'HTTP 429':
            break
    return blob, status


def site_filters(blob):
    """The site's own filters: India (its country value, else its Indian places) and its marketing job family."""
    country, places, family = {}, {}, {}

    def walk(parameter, label, values):
        for value in values or []:
            if not isinstance(value, dict):
                continue
            if isinstance(value.get('values'), list):
                walk(value.get('facetParameter') or parameter, str(value.get('descriptor') or label), value['values'])
                continue
            name = str(value.get('descriptor') or '')
            if not parameter or not value.get('id'):
                continue
            if re.fullmatch(r'\s*India\s*', name, re.I):
                country.setdefault(parameter, []).append(value['id'])
            elif re.search(r'\bIndia\b|Bengaluru|Bangalore|Chennai', name, re.I):
                places.setdefault(parameter, []).append(value['id'])
            elif re.search(r'marketing', name, re.I) and re.search(r'job|famil|categor|function|department|team|area', parameter + ' ' + label, re.I):
                family.setdefault(parameter, []).append(value['id'])

    for facet in blob.get('facets') or []:
        if isinstance(facet, dict):
            walk(facet.get('facetParameter'), str(facet.get('descriptor') or ''), facet.get('values'))
    india = {}
    if country:
        parameter = sorted(country)[0]
        india = {parameter: country[parameter]}
    elif places:
        parameter = max(sorted(places), key=lambda name: len(places[name]))
        india = {parameter: places[parameter]}
    marketing = {}
    if family:
        parameter = sorted(family)[0]
        marketing = {parameter: family[parameter][:10]}
    return india, marketing


def search(fetcher, base, text, facets, head=None, pages=6):
    """Postings for one query. Workday states the total on the first page only."""
    rows, total, status = [], 0, 'HTTP 200'
    for page in range(pages):
        if page == 0 and head is not None:
            blob = head
        else:
            blob, status = paced(fetcher, base + '/jobs', {'appliedFacets': facets, 'limit': 20, 'offset': page * 20, 'searchText': text})
        if not isinstance(blob, dict) or not isinstance(blob.get('jobPostings'), list):
            return rows, False, status
        if page == 0:
            total = blob.get('total') or 0
        rows.extend(blob['jobPostings'])
        if len(blob['jobPostings']) < 20 or len(rows) >= total:
            return rows, True, status
        if out_of_time():
            return rows, False, DEFERRED
    return rows, False, status


def read_board(board, fetcher, scan):
    host = board['host']; tenant = board['slug']; site = board['site']
    if not re.fullmatch(r'[a-z0-9-]+\.wd\d+\.myworkdayjobs\.com', host) or not all(re.fullmatch(r'[A-Za-z0-9_-]+', x) for x in (tenant, site)):
        return [], False, 'Invalid career-site configuration'
    if out_of_time():
        return [], False, DEFERRED
    base = f'https://{host}/wday/cxs/{tenant}/{site}'
    terms = board.get('searchTerms') or ['marketing']
    # The first answer lists the site's filters; narrowing to India, and to the marketing job family where the
    # site has one, keeps the read to a few requests.
    first, status = paced(fetcher, base + '/jobs', {'appliedFacets': {}, 'limit': 20, 'offset': 0, 'searchText': ''})
    if not isinstance(first, dict) or not isinstance(first.get('jobPostings'), list):
        return [], False, LIMITED if status == 'HTTP 429' else status or 'Career search unavailable'
    india, marketing = site_filters(first)
    if india and marketing:
        # The marketing family first, then a text search, because growth roles are sometimes filed under another family.
        queries = [('', {**india, **marketing}, None)] + [(term, india, None) for term in terms]
    elif india:
        queries = [(term, india, None) for term in terms]
    elif (first.get('total') or 0) <= 100:
        queries = [('', {}, first)]
    else:
        queries = [(f'{term} {place}', {}, None) for term in terms for place in PLACES]
    rows, seen, complete, limited = [], set(), True, False
    today = dt.datetime.now(dt.timezone(dt.timedelta(hours=5, minutes=30))).date().isoformat()
    for text, applied, head in queries:
        if out_of_time():
            complete = False
            break
        family_read = bool(india and marketing)
        found, whole, status = search(fetcher, base, text, applied, head, pages=3 if text and family_read else 6)
        # A text search is fuzzy and long; its tail past three pages is not worth the requests when the family was read in full.
        whole = whole or bool(text and family_read and len(found) >= 60)
        if not whole:
            complete = False
            limited = limited or status == 'HTTP 429'
        for row in found:
            if not isinstance(row, dict):
                continue
            title = row.get('title') or ''; loc = row.get('locationsText') or ''; path = row.get('externalPath') or ''
            # Only titles the matcher could accept are worth a detail request.
            if path in seen or not path.startswith('/job/') or not scan.ROLE.search(title) or scan.EXCLUDE.search(title) or not scan.is_relevant(title, 'Chennai', ''):
                continue
            seen.add(path)
            # Pre-filter location; full role eligibility is checked after detail retrieval.
            if not re.search(r'chennai|bengaluru|bangalore|sriperumbudur|oragadam|chengalpattu|thiruvallur|tiruvallur|pallavaram|remote|india|\d+ locations|multiple locations', loc + ' ' + path, re.I):
                continue
            if out_of_time():
                complete = False
                break
            detail, detail_status = paced(fetcher, base + path)
            if not isinstance(detail, dict):
                complete = False
                limited = limited or detail_status == 'HTTP 429'
                continue
            info = detail.get('jobPostingInfo') or {}
            url = info.get('externalUrl', '')
            if parts(url) != (host, site, path) or info.get('canApply') is not True or info.get('posted') is not True:
                continue
            deadline = (info.get('endDate') or '')[:10]
            if deadline and deadline < today:
                continue
            location = info.get('location') or loc
            locations = info.get('additionalLocations') or []
            if locations:
                location += ' / ' + ' / '.join(str(x) for x in locations)
            remote = bool(re.search(r'fully remote|^remote$', info.get('remoteType') or '', re.I) or re.search(r'\bremote\b', location, re.I))
            company = (detail.get('hiringOrganization') or {}).get('name') if tenant == 'hitachi' else board['company']
            html = info.get('jobDescription') or ''
            description = scan.plain(html)
            posted = (info.get('startDate') or '')[:10]
            rows.append({'id': info.get('jobReqId', ''), 'title': info.get('title', title), 'location': location, 'remote': remote, 'description': description, 'url': url,
                         'requisition': info.get('jobReqId', ''), 'posted': posted, 'closesOn': deadline or None, 'api': base + path, 'kind': 'workday', 'slug': tenant,
                         'company': company or board['company'], 'department': '',
                         'employerDescription': {'html': html, 'plain': description, 'facts': [['Location', location], ['Employment', info.get('timeType') or ''], ['Published', posted], ['Description checked', today]]}})
    return rows, complete, 'Search complete' if complete else LIMITED if limited else PARTIAL
