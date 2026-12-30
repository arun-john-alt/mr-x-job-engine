"""Employer-first discovery through recruiting APIs and public employer career data.

API GETs use their documented contracts, not HTML scraping or login bypass.
No application POSTs, authentication, or candidate information are involved.
"""
import datetime as dt
from concurrent.futures import ThreadPoolExecutor
try:
    from scripts import workday_connector as workday
    from scripts.compensation import extract as compensation_terms
except ModuleNotFoundError:
    import workday_connector as workday
    from compensation import extract as compensation_terms
import hashlib
import json
import re
import time
import urllib.parse
from pathlib import Path

API_HOSTS={'api.smartrecruiters.com','api.ashbyhq.com','api.lever.co','boards-api.greenhouse.io','apply.workable.com'}
CUSTOM_GREENHOUSE={'databricks.com':'databricks','www.mongodb.com':'mongodb','jobs.elastic.co':'elastic'}
JOB_HOSTS={'jobs.smartrecruiters.com','jobs.ashbyhq.com','jobs.lever.co','job-boards.greenhouse.io','job-boards.eu.greenhouse.io','boards.greenhouse.io','careers.kula.ai','apply.workable.com'}

def norm(value):
    return re.sub(r'[^a-z0-9]+',' ',str(value).casefold()).strip()

def exact_key(url):
    p=workday.parts(url)
    if p:return ('workday',p[0],p[1]+p[2])
    u=urllib.parse.urlsplit(url); parts=u.path.strip('/').split('/')
    if u.scheme!='https' or u.username or u.password:return None
    if u.hostname in CUSTOM_GREENHOUSE:
        values=urllib.parse.parse_qs(u.query).get('gh_jid',[])
        if values and len(set(values))==1 and re.fullmatch(r'\d+',values[0]):return ('greenhouse',CUSTOM_GREENHOUSE[u.hostname],values[0])
        return None
    if u.hostname=='careers.kula.ai' and len(parts)==2:
        ident=re.match(r'(\d+)-',parts[1])
        return ('kula',parts[0].lower(),ident[1]) if ident else None
    if u.hostname=='jobs.smartrecruiters.com' and len(parts)==2:
        ident=re.match(r'\d+',parts[1])
        return ('smart',parts[0].lower(),ident[0]) if ident else None
    if u.hostname in ('jobs.ashbyhq.com','jobs.lever.co') and len(parts)>=2:
        return ('ashby' if 'ashby' in u.hostname else 'lever',parts[0].lower(),parts[1])
    if u.hostname in ('job-boards.greenhouse.io','job-boards.eu.greenhouse.io','boards.greenhouse.io') and len(parts)==3 and parts[1]=='jobs':
        return ('greenhouse',parts[0].lower(),parts[2])
    return None

INDIANA=re.compile(r'indianapolis|fort wayne|carmel|bloomington|south bend|evansville|fishers|lafayette|noblesville|muncie|united states|\busa?\b',re.I)

# "Bengaluru, IN" is India and "Columbus, IN" is Indiana; only a known Indian place, or no place at all, makes IN a country.
INDIAN_PLACE=re.compile(r'\b(?:bengaluru|bangalore|chennai|mumbai|navi mumbai|thane|pune|hyderabad|secunderabad|gurgaon|gurugram|noida|delhi|ncr|kolkata|ahmedabad|gandhinagar|vadodara|surat|kochi|cochin|coimbatore|madurai|trichy|tiruchirappalli|salem|hosur|sriperumbudur|jaipur|udaipur|indore|bhopal|nagpur|nashik|lucknow|kanpur|chandigarh|mohali|ludhiana|bhubaneswar|visakhapatnam|vizag|vijayawada|mysore|mysuru|mangalore|mangaluru|hubli|goa|thiruvananthapuram|trivandrum|patna|ranchi|guwahati|dehradun|faridabad|karnataka|tamil nadu|maharashtra|telangana|andhra pradesh|haryana|kerala|gujarat|rajasthan|punjab|west bengal|uttar pradesh|KA|TN|MH|TS|TG|HR|UP|DL|GJ|KL|WB|AP|RJ)\b',re.I)

def names_indian_place(part):
    return bool(INDIAN_PLACE.search(part)) or not re.sub(r'\bremote\b|\bhybrid\b|\bwork from home\b|\bIN\b|[\W_]+','',part,flags=re.I)

def india_code(location):
    """Spell out the country code IN as India, one place at a time; Indiana and the word "in" are left alone."""
    # "Bengaluru, IN", "IN - Bangalore", "IN-Pune" and "IN Bangalore" all carry the country code.
    # "CA - Remote; IN - Remote; TX - Remote" lists American states; there IN is Indiana.
    if len(re.findall(r'(?:^|;)\s*(?:A[LKZR]|C[AOT]|DE|FL|GA|HI|I[DLA]|K[SY]|LA|M[EDAINSOT]|N[EVHJMYCD]|O[HKR]|PA|RI|S[CD]|T[NX]|UT|V[TA]|W[AVIY])\s*[-\u2013]',location))>=1:return '; '.join(part.strip() for part in location.split(';'))
    return '; '.join(part.strip() if INDIANA.search(part) or re.search(r',\s*IN\b',part) and not names_indian_place(part) else 'India (Remote)' if re.fullmatch(r'\s*(?:remote\s*[(/]\s*IN\s*\)?|IN\s*/\s*remote)\s*',part,re.I) else re.sub(r'(?<=[,(/\-] )IN\b|(?<=,)IN\b|^IN$|^IN(?=\s*[-\u2013\u2014:]\s*\S)|^IN(?=\s+[A-Z][a-z])','India',part.strip()) for part in location.split(';'))

COUNTRIES=re.compile(r'\b(?:ukraine|romania|georgia|bulgaria|egypt|serbia|azerbaijan|indonesia|germany|kazakhstan|united states|usa|spain|netherlands|armenia|hungary|portugal|moldova|philippines|poland|united kingdom|canada|australia|singapore|france|italy|ireland|brazil|mexico|argentina|colombia|chile|peru|turkey|israel|united arab emirates|nigeria|kenya|south africa|pakistan|bangladesh|sri lanka|nepal|vietnam|thailand|malaysia|japan|china|south korea|new zealand|sweden|norway|denmark|finland|switzerland|austria|belgium|czechia|czech republic|greece|croatia|estonia|latvia|lithuania|slovakia|slovenia|cyprus|malta|luxembourg)\b',re.I)

def several_countries(location):
    """True when a location names India among at least two other countries: a role open in many countries, not an India role."""
    return bool(re.search(r'\bindia\b',re.sub(r'\(fully remote India\)','',location),re.I)) and len({name.lower() for name in COUNTRIES.findall(location)})>=2

def excludes_india(location):
    """True for "APAC (excluding India)": the one place the location names India to leave out."""
    return bool(re.search(r'\b(?:excluding|except(?: for)?|excl\.?|outside(?: of)?|not in)\s+india\b',location,re.I))

REMOTE=re.compile(r'\bremote\b|home.based|\bwork(?:ing)?[ -]from[ -]home\b|\bWFH\b|\btelecommut',re.I)

def remote_label(location,remote):
    """Say in the location what the feed's remote flag says, so the place rules can read it."""
    if remote and re.search(r'\bindia\b',location,re.I) and not several_countries(location) and not excludes_india(location):return location+' (fully remote India)'
    if remote and not re.search(r'remote',location,re.I):return location+' (remote)'
    return location

# Ashby sets isRemote on every hybrid posting, so there the employer's own sentence decides: "This is a remote, India-based role".
SAYS_REMOTE=re.compile(r'\b(?:this is an?|(?:this|the) (?:role|position|job) is(?: an?)?)\s+(?:fully |100% |completely )?remote\b(?![- ](?:first|friendly))|\bfully[- ]remote (?:role|position|job)\b',re.I)

def says_remote(text):
    return bool(SAYS_REMOTE.search(text)) and not re.search(r'\bhybrid\b',text,re.I)

def own_page_posting(url,ident):
    """True when an employer's own careers address carries exactly this Greenhouse posting's id."""
    try:u=urllib.parse.urlsplit(url)
    except ValueError:return False
    if u.scheme!='https' or not u.hostname or u.username or u.password:return False
    values=urllib.parse.parse_qs(u.query).get('gh_jid',[])
    return len(values)==1 and values[0]==str(ident) and bool(re.fullmatch(r'\d+',values[0]))

def api_url(kind,slug,ident=None,offset=0):
    if not re.fullmatch(r'[A-Za-z0-9_-]+',slug):raise ValueError('Invalid board identifier')
    if ident and not re.fullmatch(r'[A-Za-z0-9_-]+',str(ident)):raise ValueError('Invalid posting identifier')
    if kind=='smart':return f'https://api.smartrecruiters.com/v1/companies/{slug}/postings'+(f'/{ident}' if ident else f'?limit=100&offset={offset}&country=in')
    if kind=='ashby':return f'https://api.ashbyhq.com/posting-api/job-board/{slug}?includeCompensation=true'
    if kind=='lever':return f'https://api.lever.co/v0/postings/{slug}'+(f'/{ident}' if ident else f'?mode=json&limit=20&skip={offset}')
    if kind=='greenhouse':return f'https://boards-api.greenhouse.io/v1/boards/{slug}/jobs'+(f'/{ident}' if ident else '')
    raise ValueError('Unsupported public API')

def get_json(fetcher,url):
    # Only endpoints generated above reach this function. Web pages still use robots checks.
    if urllib.parse.urlsplit(url).hostname not in API_HOSTS:return None,'Unsupported API host'
    text,status=fetcher.request(url,headers={'Accept':'application/json'})
    if not text:return None,status
    try:return json.loads(text),status
    except ValueError:return None,'Invalid API JSON'

def lever_date(created):
    # Lever publishes creation time as epoch milliseconds.
    try:return dt.datetime.fromtimestamp(int(created)/1000,dt.timezone.utc).date().isoformat()
    except (TypeError,ValueError,OverflowError,OSError):return ''

def normalize(board,row,scan):
    kind,slug=board['kind'],board['slug']
    if kind=='workday':return dict(row,compensation=compensation_terms({},row.get('description',''))) if row.get('id') and row.get('url') else None
    ident=str(row.get('id',''))
    if row.get('active') is False:return None
    title=row.get('name') if kind=='smart' else row.get('text') if kind=='lever' else row.get('title')
    if kind=='smart':
        l=row.get('location') or {};loc=re.sub(r'(?:,\s*)+,', ',', l.get('fullLocation') or ', '.join(str(l[k]) for k in ['city','region','country'] if l.get(k))).strip(', ')
        remote=l.get('remote') is True
        sections=(row.get('jobAd') or {}).get('sections') or {}
        desc='\n'.join(scan.plain(v.get('text','')) for v in sections.values() if isinstance(v,dict))
        url=f'https://jobs.smartrecruiters.com/{slug}/{ident}'
        req=row.get('refNumber','');posted=row.get('releasedDate','')
        company=board['company']
    elif kind=='ashby':
        loc='; '.join(dict.fromkeys(filter(None,[row.get('location') or ''] + [item.get('location') or '' for item in row.get('secondaryLocations') or [] if isinstance(item,dict)])));remote=row.get('workplaceType')=='Remote' or row.get('workplaceType')=='Hybrid' and row.get('isRemote') is True and says_remote(row.get('descriptionPlain') or scan.plain(row.get('descriptionHtml',''))) or row.get('workplaceType') not in ('Hybrid','OnSite') and (row.get('isRemote') is True or bool(REMOTE.search(loc+' '+str(title))) or bool(board.get('remoteOnlyEvidence')))
        desc=row.get('descriptionPlain') or scan.plain(row.get('descriptionHtml',''))
        url=row.get('jobUrl','');req=ident;posted=row.get('publishedAt','');company=board['company']
        if row.get('isListed') is False:return None
    elif kind=='lever':
        loc=(row.get('categories') or {}).get('location') or ''
        # Lever's default workplace type is "unspecified"; then the location says it.
        remote=row.get('workplaceType')=='remote' or row.get('workplaceType') not in ('on-site','onsite','hybrid') and bool(REMOTE.search(loc+' '+str(title)))
        # A Lever list keeps its heading ("Requirements", "Nice to have") beside its content; both belong to the text.
        desc='\n'.join(filter(None,[scan.plain(row.get('description',''))]+[scan.plain(x.get(part) or '') for x in (row.get('lists') or []) if isinstance(x,dict) for part in ('text','content')]+[scan.plain(row.get('additional',''))]))
        url=row.get('hostedUrl','');req=ident;posted=lever_date(row.get('createdAt'));company=board['company']
    else:
        loc=(row.get('location') or {}).get('name') or '';remote=bool(REMOTE.search(loc+' '+str(title))) or bool(board.get('remoteOnlyEvidence'))
        # Greenhouse sends its HTML escaped, so one pass only reveals the tags; the second removes them.
        desc=scan.plain(scan.plain(row.get('content','')));url=row.get('absolute_url','');req=ident;posted=row.get('first_published') or row.get('updated_at','');company=board['company']
        if urllib.parse.urlsplit(url).hostname in CUSTOM_GREENHOUSE and exact_key(url)==('greenhouse',slug.lower(),ident):
            url=f'https://job-boards.greenhouse.io/{slug}/jobs/{ident}'
        # Many employers serve their Greenhouse postings from their own careers page. The row came from this board's
        # own feed; when its address carries the same posting id, link Greenhouse's page for it, which forwards there.
        elif urllib.parse.urlsplit(url).hostname not in JOB_HOSTS and own_page_posting(url,ident):
            url=f'https://job-boards.greenhouse.io/{slug}/jobs/{ident}'
    # A bare "Remote" often has its country in a structured field of the feed; say it, so the place rules can read it.
    if re.fullmatch(r'\W*(?:fully\s+|100%\s+)?remote\W*',loc or '',re.I):
        address=row.get('address') if isinstance(row.get('address'),dict) else {}
        postal=address.get('postalAddress') if isinstance(address.get('postalAddress'),dict) else {}
        country=postal.get('addressCountry') if kind=='ashby' else row.get('country') if kind=='lever' else None
        if isinstance(country,str) and country.strip():loc=f"Remote ({'India' if country.strip().upper() in ('IN','IND') else country.strip()})"
    loc=remote_label(india_code(loc),remote)
    if not ident or not title or not scan.valid_url(url,JOB_HOSTS):return None
    return dict(id=ident,title=title.strip(),company=company,location=loc,remote=remote,description=desc,url=url,requisition=str(req),posted=str(posted or '')[:10],api=api_url(kind,slug,ident),kind=kind,slug=slug,department=department_of(kind,row),employment=employment_of(kind,row),compensation=compensation_terms(row,desc))

def department_of(kind,row):
    """The employer's own department for the posting, in whichever field its feed uses; the team stands in where no department is given."""
    label=lambda value:str(value.get('label') or '') if isinstance(value,dict) else value if isinstance(value,str) else ''
    if kind=='greenhouse':return '; '.join(str(x.get('name') or '') for x in (row.get('departments') or []) if isinstance(x,dict))
    if kind=='ashby':return label(row.get('department')) or label(row.get('team'))
    if kind=='smart':return '; '.join(filter(None,[label(row.get('function')),label(row.get('department'))]))
    categories=row.get('categories') if isinstance(row.get('categories'),dict) else {}
    return label(categories.get('department')) or label(categories.get('team'))

def employment_of(kind,row):
    """The employer's own employment type ("Contract", "Full-time") in whichever field its feed uses."""
    label=lambda value:str(value.get('label') or '') if isinstance(value,dict) else value if isinstance(value,str) else ''
    if kind=='greenhouse':return '; '.join(label(x.get('value')) for x in (row.get('metadata') or []) if isinstance(x,dict) and re.fullmatch(r'(?:employment|contract|worker) type',str(x.get('name') or '').strip(),re.I))
    if kind=='ashby':return label(row.get('employmentType'))
    if kind=='smart':return label(row.get('typeOfEmployment'))
    categories=row.get('categories') if isinstance(row.get('categories'),dict) else {}
    return label(categories.get('commitment'))

def relevant(row,scan):
    if not scan.ROLE.search(row['title']):return False
    location='Remote India' if row['remote'] and re.search(r'\bindia\b',row['location'],re.I) else row['location']
    if not scan.is_relevant(row['title'],location,row['description']):return False
    if not re.search(r'chennai|sriperumbudur|oragadam|chengalpattu|thiruvallur|tiruvallur|pallavaram',row['location'],re.I):
        if not row['remote'] or not re.search(r'\bindia\b',row['location'],re.I):return False
        if re.search(r'(?:must|only|based|reside|located).{0,60}(?:bangalore|bengaluru|pune|mumbai|gujarat|maharashtra)|(?:hybrid|onsite)\s+(?:role|position)|relocat',row['description'],re.I):return False
    return True

def read_board(board,fetcher,scan):
    if board['kind']=='workday':return workday.read_board(board,fetcher,scan)
    rows=[];offset=0;complete=False
    for _ in range(20):
        blob,status=get_json(fetcher,api_url(board['kind'],board['slug'],offset=offset))
        if blob is None:return rows,False,status
        batch=blob if isinstance(blob,list) else blob.get('content' if board['kind']=='smart' else 'jobs',[])
        if not isinstance(batch,list):return rows,False,'Malformed job feed'
        rows.extend(batch)
        if board['kind'] in ('ashby','greenhouse') or len(batch)<(20 if board['kind']=='lever' else 100) or board['kind']=='smart' and offset+len(batch)>=blob.get('totalFound',10**9):
            complete=True;break
        offset+=len(batch)
    return rows,complete,'Complete' if complete else 'Page cap reached; absence is not closure'

def application_evidence(board,row,item):
    kind=board['kind']
    # Two addresses that carry no posting identity are not the same posting.
    same=lambda url:exact_key(item['url']) is not None and exact_key(url or '')==exact_key(item['url'])
    if kind=='workday':return True  # read_board already requires canApply, posted and exact identity.
    if kind=='smart':return row.get('active') is True and same(row.get('applyUrl'))
    if kind=='ashby':return row.get('isListed') is not False and same(row.get('applyUrl'))
    if kind=='lever':return same(row.get('applyUrl'))
    return str(row.get('id'))==item['id'] and (same(row.get('absolute_url')) or own_page_posting(row.get('absolute_url',''),item['id']) and exact_key(item['url'])==('greenhouse',board['slug'].lower(),item['id']))

def collect_kula(board, fetcher, scan):
    base = f"https://careers.kula.ai/{board['slug']}"
    html, status = fetcher.page(base)
    if html is None:
        return board, [], [], status
    page = scan.Page(); page.feed(html)
    links = sorted({urllib.parse.urljoin(base, href) for href in page.links
                    if exact_key(urllib.parse.urljoin(base, href)) and
                    exact_key(urllib.parse.urljoin(base, href))[:2] == ('kula', board['slug'].lower())})
    if not links:
        return board, [], [], 'Unconfirmed: no job links returned'
    selected = []
    failures = []
    for url in links:
        # Kula's published route contains the full job title; only fetch role-family leads.
        if not re.search(r'marketing|growth|demand|paid|seo|ppc|cmo', urllib.parse.urlsplit(url).path, re.I):
            continue
        html, detail_status = fetcher.page(url)
        if html is None:
            failures.append(detail_status); continue
        detail = scan.Page(); detail.feed(html)
        rows = [node for node in detail.jsonld if isinstance(node, dict) and node.get('@type') == 'JobPosting']
        if len(rows) != 1:
            failures.append('Missing exact JobPosting'); continue
        row = rows[0]
        ident = str(row.get('identifier', {}).get('value', ''))
        if ident != exact_key(url)[2] or row.get('directApply') is not True or not re.search(r'apply', ' '.join(detail.text), re.I):
            failures.append('Application evidence unavailable'); continue
        locations = row.get('jobLocation', [])
        if isinstance(locations, dict): locations = [locations]
        location = '; '.join(', '.join(str(place.get('address', {}).get(key, '')) for key in ('addressLocality','addressRegion','addressCountry')) for place in locations)
        description = scan.plain(row.get('description', ''))
        posting = dict(id=ident, title=row.get('title','').strip(), company=board['company'],
                       location=location, remote=row.get('jobLocationType')=='TELECOMMUTE',
                       description=description, url=url, api=url, posted=row.get('datePosted','')[:10],
                       kind='kula', slug=board['slug'], department='', employment=str(row.get('employmentType') or ''),
                       compensation=compensation_terms(row,description),
                       employerDescription=dict(html=row.get('description',''), plain=description,
                           facts=[['Location',location],['Employment',row.get('employmentType','')],
                                  ['Description checked',dt.datetime.now(dt.timezone.utc).date().isoformat()]]))
        if relevant(posting,scan): selected.append(posting)
    return board, links, selected, ('Partial: '+ '; '.join(sorted(set(failures))) if failures else 'Complete')


def collect_workable(board, fetcher, scan):
    """Workable's documented careers-widget feed: one request returns every published job for the account."""
    slug = board['slug']
    if not re.fullmatch(r'[A-Za-z0-9_-]+', slug):
        return board, [], [], 'Invalid board identifier'
    endpoint = f'https://apply.workable.com/api/v1/widget/accounts/{slug}?details=true'
    text, status = fetcher.request(endpoint, headers={'Accept':'application/json'})
    for pause in (6, 12):
        # Workable limits bursts; wait and ask again rather than report a failure.
        if status != 'HTTP 429':
            break
        time.sleep(pause)
        text, status = fetcher.request(endpoint, headers={'Accept':'application/json'})
    if not text:
        return board, [], [], status
    try:
        rows = json.loads(text).get('jobs')
    except (ValueError, AttributeError):
        return board, [], [], 'Invalid API JSON'
    if not isinstance(rows, list):
        return board, [], [], 'Malformed job feed'
    today = dt.datetime.now(dt.timezone.utc).date().isoformat()
    selected = []
    for row in rows:
        code = str(row.get('shortcode', ''))
        link = f'https://apply.workable.com/j/{code}'
        # Exact application evidence: the feed's own posting and apply links must both carry this shortcode.
        if not re.fullmatch(r'[A-Z0-9]{6,16}', code) or row.get('url') != link or not str(row.get('application_url', '')).startswith(link):
            continue
        places = [place for place in row.get('locations') or [] if isinstance(place, dict) and not place.get('hidden')]
        location = '; '.join(', '.join(str(place[key]) for key in ('city','region','country') if place.get(key)) for place in places) or ', '.join(str(row[key]) for key in ('city','state','country') if row.get(key))
        remote = row.get('telecommuting') is True
        location = remote_label(location, remote)
        html = str(row.get('description') or '')
        description = scan.plain(html)
        posted = str(row.get('published_on') or row.get('created_at') or '')[:10]
        posting = dict(id=code, title=str(row.get('title', '')).strip(), company=board['company'], location=location, remote=remote,
                       description=description, url=link, api=link, requisition=code, posted=posted, kind='workable', slug=slug,
                       department=str(row.get('department') or ''), employment=str(row.get('employment_type') or ''), compensation=compensation_terms(row, description),
                       employerDescription=dict(html=html, plain=description, facts=[['Location', location], ['Employment', str(row.get('employment_type') or '')], ['Published', posted], ['Description checked', today]]))
        if posting['title'] and description and relevant(posting, scan):
            selected.append(posting)
    return board, rows, selected, 'Complete'


def collect_board(board,cfg,scan):
    fetcher=scan.Fetcher({**cfg,'allowedHosts':list(set(cfg['allowedHosts'])|API_HOSTS|JOB_HOSTS)})
    if board['kind']=='kula':return collect_kula(board,fetcher,scan)
    if board['kind']=='workable':return collect_workable(board,fetcher,scan)
    raw,complete,status=read_board(board,fetcher,scan)
    selected=[];failures=[]
    for row in raw:
        # One row with a missing or misshapen field does not cost the employer its other postings.
        try:item=normalize(board,row,scan)
        except (AttributeError,KeyError,TypeError,ValueError):
            failures.append('Malformed posting');continue
        # These two feeds list roles without their text; a title that falls just short is read in full before it is judged.
        if not item or not (relevant(item,scan) or board['kind'] in ('smart','greenhouse') and getattr(scan,'worth_reading',lambda posting:False)(item)):continue
        if board['kind'] in ('smart','greenhouse'):
            detail,detail_status=get_json(fetcher,item['api'])
            # A posting the listing still carries but whose text could not be read is an incomplete read, not a closed vacancy.
            if not detail:
                failures.append(str(detail_status or 'No posting detail'));continue
            expected=exact_key(item['url'])
            item=normalize(board,detail,scan)
            if not item or exact_key(item['url'])!=expected:continue
            row=detail
        if item and relevant(item,scan) and item['description'] and application_evidence(board,row,item):selected.append(item)
    if failures and status=='Complete':status='Partial: '+'; '.join(sorted(set(failures)))
    return board,raw,selected,status

def safe_collect(board,cfg,scan):
    # One connector failure cannot discard results from all other employers.
    for attempt in range(2):
        try:
            result=collect_board(board,cfg,scan)
            if result[3].lower().startswith(('http 5','timeout','urlerror','connectionreseterror','remotedisconnected')) and attempt==0:continue
            return result
        except Exception as exc:
            if attempt:return board,[],[],'Connector error: '+type(exc).__name__
    return result
