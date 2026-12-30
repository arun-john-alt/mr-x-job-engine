"""Read public employer vacancies and compare them with the anonymous CV profile."""
import argparse
import datetime as dt
import hashlib
import json
import math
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
WORKDAY_BUDGET_SECONDS = 300
ROLE = re.compile(r'\bmarketing\b|\bmarketers?\b|\bgrowth\b|\bdemand[- ]gen(?:eration)?\b|\bpaid (?:media|social|search|acquisition)\b|\bacquisition\b|\bseo\b|\bsem\b|\bppc\b|\babm\b|\baccount[- ]based\b|\bsearch engine (?:optimi[sz]ation|marketing)\b|\blifecycle\b|\bcmo\b|\bbrand(?:ing)?\b', re.I)
# 'Lead' counts as manager level (confirmed by the user); 'lead generation' is a function, not a level.
# General manager grades (GM, AGM, DGM) and assistant vice president sit above manager in Indian companies.
SENIORITY = re.compile(r'\bmanager\b|\bdirector\b|\bhead\b|\b[ase]?vp\b|vice[- ]president|\bpresident\b|\b[ad]?gm\b|chief marketing|\bchief (?:growth|brand|digital|revenue) officer\b|\bcmo\b|\blead\b(?!\s*gen)|\bleader\b', re.I)
NOT_MARKETING = re.compile(r'\b(?:sales|engineering|engineer|developer|software|tech(?:nical)? lead|recruitment|recruiting|talent|customer success|client|account (?:manager|management|executive|director)|business development|partnerships?|community|employer brand(?:ing)?|designer|program manager|project manager)\b', re.I)
MARKETING_TITLE = re.compile(r'marketing|\bmarketers?\b|demand|paid media|\bppc\b|\bseo\b|\bsem\b|\babm\b|\baccount[- ]based\b|search engine optimi[sz]ation|\bcmo\b|\bpaid (?:social|search|acquisition)\b', re.I)
JUNIOR = re.compile(r'\bfreelance\b|\btranslat|\blinguist|\bintern(?:ship)?\b|\btrainee\b|\bjunior\b|\bentry.level|\bgraduate\b', re.I)


# The function a title names sits beside its level word: "Customer Success Manager - Marketing Cloud" is customer
# success, "Program Manager, Influencer Marketing" is marketing. A marketing word elsewhere in the title does not decide.
PRODUCT_NAMES = re.compile(r'\bmarketing cloud\b|\bgrowth multiplier\b|\bmarketing platform\b|\bmarketing hub\b', re.I)
TITLE_PHRASES = [(re.compile(pattern, re.I), token) for pattern, token in [
    (r'demand[- ]gen(?:eration)?', 'demandgen'), (r'paid (?:media|social|search|acquisition)', 'paidmedia'), (r'(?:user|customer) acquisition', 'useracquisition'),
    (r'talent acquisition', 'recruiting'), (r'customer (?:success|support|experience|service|care)', 'customersuccess'), (r'business development', 'bizdev'),
    (r'account[- ]based', 'abm'), (r'pre-?sales', 'presales'), (r'human resources', 'hr'), (r'vice president', 'vp'), (r'tech(?:nical)? lead', 'techlead'),
    (r'data cent(?:er|re)', 'datacenter'), (r'real estate', 'realestate'), (r'supply chain', 'supply'), (r'product[- ]led growth', 'growth'),
    (r'vice-president', 'vp'), (r'search engine (?:optimi[sz]ation|marketing)', 'seo'), (r'chief of staff', 'chiefofstaff'), (r'office of the \w+', 'chiefofstaff'),
    (r'fp\s*&\s*a', 'fpa')]]
LEVEL_TOKENS = {'manager', 'director', 'head', 'vp', 'lead', 'leader', 'chief', 'officer', 'cmo', 'president', 'svp', 'avp', 'evp', 'gm', 'agm', 'dgm'}
# Lifecycle, brand and SEM name marketing only when no other function's word qualifies them: "Product Lifecycle Manager",
# "Brand Protection Manager" and "Scanning Electron Microscope (SEM) Lab Manager" are other work.
CONTEXT_TOKENS = {'lifecycle', 'brand', 'sem'}
SOLID_TOKENS = {'marketing', 'marketer', 'marketers', 'demandgen', 'paidmedia', 'useracquisition', 'seo', 'ppc', 'cmo', 'branding', 'abm'}
CORE_TOKENS = SOLID_TOKENS | CONTEXT_TOKENS
CONTEXT_BLOCKERS = {'development', 'asset', 'assets', 'employee', 'contract', 'contracts', 'protection', 'store', 'stores', 'outlet', 'ambassador', 'safety', 'value'}
LABORATORY_TOKENS = {'microscope', 'microscopy', 'electron', 'lab', 'laboratory', 'hardware'}
WEAK_TOKENS = {'growth', 'acquisition'}
# These decide wherever they stand, unless they directly qualify a marketing word ("Developer Marketing Manager").
FIXED_TOKENS = {'engineer', 'engineers', 'developer', 'developers', 'designer', 'architect', 'scientist', 'recruiter', 'recruiting', 'recruitment', 'hrbp', 'counsel',
                'attorney', 'accountant', 'analyst', 'techlead', 'consultant', 'consultants', 'writer', 'editor', 'animator', 'producer', 'presales', 'chiefofstaff', 'professor', 'trainer'}
OTHER_TOKENS = FIXED_TOKENS | {'sales', 'engineering', 'software', 'technical', 'consulting', 'talent', 'customersuccess', 'support', 'account', 'accounts', 'bizdev',
                               'solutions', 'solution', 'success', 'product', 'finance', 'legal', 'design', 'research', 'security', 'partnerships', 'partnership',
                               'alliances', 'people', 'hr', 'supply', 'procurement', 'merchandising', 'category', 'pricing', 'investor', 'datacenter', 'realestate',
                               'compliance', 'risk', 'audit', 'treasury', 'tax', 'payroll', 'facilities', 'infrastructure', 'platform', 'qa', 'quality',
                               'delivery', 'process', 'fpa', 'medical', 'creative', 'faculty', 'servicing', 'office', 'admin', 'administrative', 'store'}
# A general word takes its function from the word before it: "Lifecycle Operations", "Sales Operations", "Marketing Data".
INHERITING_TOKENS = {'operations', 'ops', 'program', 'programs', 'project', 'projects', 'strategy', 'strategic', 'planning', 'data', 'analytics', 'technology',
                     'automation', 'science', 'insights', 'enablement', 'communications', 'content', 'excellence', 'effectiveness', 'performance'}
# Only these look past their own phrase when nothing precedes them: "Program Manager, Influencer Marketing".
OPEN_TOKENS = {'program', 'programs', 'project', 'projects', 'strategy', 'strategic', 'operations', 'ops', 'planning', 'performance'}
JOINERS = {'and', '&', '/', '+'}
VETO_TOKENS = {'sales', 'presales', 'bizdev', 'customersuccess', 'support', 'account', 'accounts', 'engineering', 'recruiting', 'partnerships', 'consulting', 'product', 'procurement', 'supply'}
TITLE_SPLIT = re.compile(r'\s*(?:[,|:;@()\[\]]|\s[-\u2013\u2014]\s|[-\u2013\u2014]\s|\s[-\u2013\u2014])\s*')


def title_tokens(text):
    for pattern, token in TITLE_PHRASES:
        text = pattern.sub(f' {token} ', text)
    return re.findall(r"[a-z0-9']+|[&/+]", text.lower())


def phrase_function(tokens):
    """Read a function phrase from its head, the last word, backwards."""
    # "Pre-Sales and Marketing Manager" shares the remit with marketing, as "VP Sales & Marketing" does.
    shared = lambda index: index + 2 < len(tokens) and tokens[index + 1] in JOINERS and tokens[index + 2] in SOLID_TOKENS
    if any(token in FIXED_TOKENS and not (index + 1 < len(tokens) and tokens[index + 1] in CORE_TOKENS) and not shared(index) for index, token in enumerate(tokens)):
        return 'other'
    weak = False
    for index in range(len(tokens) - 1, -1, -1):
        token = tokens[index]
        if token in CONTEXT_TOKENS and not any(other in SOLID_TOKENS for other in tokens):
            # "Product & Brand Manager" shares the remit; "Product Lifecycle Manager" does not.
            joined = lambda place: abs(place - index) == 2 and tokens[(place + index) // 2] in JOINERS
            return 'other' if any((other in OTHER_TOKENS or other in CONTEXT_BLOCKERS) and not joined(place) for place, other in enumerate(tokens)) else 'marketing'
        if token in CORE_TOKENS:
            return 'marketing'
        if token in WEAK_TOKENS:
            weak = True
        elif token in OTHER_TOKENS and not (token in FIXED_TOKENS and index + 1 < len(tokens) and tokens[index + 1] in CORE_TOKENS):
            if index > 0 and tokens[index - 1] in JOINERS:
                # "Marketing and Partnerships", "Marketing Technology & Platform": a shared remit still counts.
                shared = phrase_function(tokens[:index - 1])
                return 'marketing' if shared == 'marketing' else 'weak' if weak or shared == 'weak' else 'other'
            return 'other'
    return 'weak' if weak else None


QUALIFIERS = {'of', 'the', 'for', 'senior', 'sr', 'associate', 'staff', 'principal', 'group', 'global', 'regional', 'general', 'executive', 'deputy', 'assistant', 'vice'}


def title_parts(title):
    """The title's parts as token lists, and the index of the first part that carries a level word."""
    parts = [title_tokens(part) for part in TITLE_SPLIT.split(PRODUCT_NAMES.sub(' ', clean_title(title))) if part and part.strip()]
    return parts, next((index for index, part in enumerate(parts) if any(token in LEVEL_TOKENS for token in part)), None)


def level_phrase(title):
    """The words that stand beside the level word: 'Engineering Manager' -> ['engineering']."""
    parts, position = title_parts(title)
    return [] if position is None else [token for token in parts[position] if token not in LEVEL_TOKENS and token not in QUALIFIERS]


def title_function(title):
    """'marketing', 'weak' (growth or acquisition only), 'other', or None when the title does not say."""
    parts, position = title_parts(title)
    if position is None:
        # "Senior Data Scientist, Marketing": the part that names the occupation decides, not the marketing word that follows it.
        # Read together, "scientist marketing" would look like the marketing of something to scientists.
        if any(any(token in FIXED_TOKENS for token in part) and phrase_function(part) == 'other' for part in parts):
            return 'other'
        return phrase_function([token for part in parts for token in part])
    later = [[token for token in part if token not in LEVEL_TOKENS] for part in parts[position + 1:]]
    earlier = [part for part in reversed(parts[:position])]
    phrase = [token for token in parts[position] if token not in LEVEL_TOKENS and token not in QUALIFIERS]
    found = phrase_function(phrase)
    general = any(token in INHERITING_TOKENS for token in phrase)
    if found is None and all(token in OPEN_TOKENS or token in JOINERS for token in phrase):
        # A bare level word, or one qualified only by a general word, takes its function from the parts that follow.
        while later and found is None:
            found = phrase_function(later.pop(0))
    # "Field Marketing - Campaign, Programs and Events Manager": the function was named before the level part.
    while earlier and found is None:
        found = phrase_function(earlier.pop(0))
    if found is None and general:
        found = 'other'
    # "Manager, Growth - Online Sales": growth alone does not outweigh another function named later in the title.
    if found == 'weak' and any(token in VETO_TOKENS for part in later for token in part):
        return 'other'
    # Lifecycle, brand or SEM alone yields to another function's word anywhere else in the title.
    if found == 'marketing' and not any(token in SOLID_TOKENS for part in parts for token in part):
        if any(token in LABORATORY_TOKENS for part in parts for token in part) or any(token in VETO_TOKENS for part in parts[position + 1:] for token in part):
            return 'other'
    return found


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


# The employer's hiring sentence. The name may hold commas ("a Senior Manager, Performance Marketing to own paid").
NAMED_ROLE = re.compile(r"(?:looking for|hiring|seeking|searching for|in search of)\s+(?:an?|our(?:\s+(?:first|next))?|the)\s+([^.;:!?\n]{3,110}?)(?=\s+(?:to|who|that|with|for|in|at|will|based)\b|\s*[.;:!?\n(]|$)|\bas\s+(?:an?|the|our)\s+([^.;:!?\n]{3,110}?),\s*you(?:'ll|\u2019ll|\s+will|\s+are)\b", re.I)
# Words that show the sentence describes a reporting line, a team or a list of openings rather than this role.
NOT_A_ROLE_NAME = re.compile(r"\breport(?:s|ing)? to\b|\bpart of\b|\bmember of\b|\bhires?\b|\bteams?\b|\bright hand\b", re.I)
SEVERAL_OPENINGS = re.compile(r"(?:,|\band\b|\bor\b)\s+(?:an?|the|our|two|three|four|five|several|many|\d+)\s", re.I)
NEGATED = re.compile(r"\b(?:not|never|also|no longer)\s+(?:currently\s+|actively\s+)?$|n['\u2019]t\s+(?:currently\s+|actively\s+)?$", re.I)
IC_TITLE = re.compile(r'\b(?:specialist|associate|analyst|executive|coordinator|representative|designer|artist|engineer|developer|editor|writer|strategist|partners?|buyer|recruiter|trainer|contractor|consultant|moderator|grader|agent)\b', re.I)
# "The scope of this role will flex as Specialist or Manager": the employer states that the opening extends to manager level.
# "In this role you will work with our strategist to lead research" is an ordinary sentence and says no such thing.
DUAL_LEVEL = re.compile(r'\b(?:scope|level|title|designation|grade)\b[^.\n]{0,60}\b(?:specialist|executive|associate|analyst)\s*(?:or|/)\s*(?:senior\s+|sr\.?\s+)?manager\b', re.I)


# A notice inviting applications for roles that may open later is not a vacancy. "Evergreen" may also be a product or team name.
FUTURE = re.compile(r'\bfuture openings?\b|\btalent (?:pool|community|network)\b|\bgeneral application\b|\bexpression of interest\b|\bevergreen\s+(?:req(?:uisition)?|roles?|positions?|posting|openings?|hiring)\b|[(\[-]\s*evergreen\s*[)\]]?\s*$|^\s*evergreen\s*[:\u2013\u2014-]', re.I)
ABBREVIATIONS = [(re.compile(r'\basst\b\.?\s*', re.I), 'Assistant '), (re.compile(r'\bjr\b\.?\s*', re.I), 'Junior '), (re.compile(r'\bsn?r\b\.?\s*', re.I), 'Senior '), (re.compile(r'\bmgr\b\.?', re.I), 'Manager')]


def expand(text):
    """Spell out level abbreviations: 'Asst. Manager' is an assistant manager, 'Jr. Manager' a junior one."""
    for pattern, word in ABBREVIATIONS:
        text = pattern.sub(word, text)
    return text


def clean_title(title):
    # Requisition formats such as "Deputy Manager_Marketing" hide whole words from a word-boundary match.
    return expand(re.sub(r'_+', ' ', title)).strip()


def level_text(title):
    """The title with the grades that only sound junior resolved: assistant vice president and assistant general manager
    are above manager; 'Assistant Manager / Manager' advertises both levels; a lone assistant manager is below."""
    level = re.sub(r'\bassistant\s+(vice[- ]president|general\s+manager)\b', r'\1', title, flags=re.I)
    return re.sub(r'\bassistant\s+manager\b', ' ', level, flags=re.I)


# "Art Director, Marketing" leads design; the word directly before the level word is the craft.
CRAFT_TITLE = re.compile(r'(?<!\band )(?<![&/+] )\b(?:art|editorial|photography|video)\s+(?:director|manager|lead|head)\b', re.I)
# A project manager runs projects, whichever team's projects they are: "Marketing Project Manager" is project management.
# Programme managers are left as they were: "Program Manager, Influencer Marketing" runs a marketing programme.
PROJECT_TITLE = re.compile(r'\bprojects?\s+(?:manager|management|lead|leader|director|head|coordinator|specialist)\b|\b(?:manager|lead|head|director)\s*(?:[,\u2013\u2014-]|of)\s*projects?\b', re.I)


def title_eligible(title):
    """Manager level or above, in a marketing function, by the title alone."""
    title = clean_title(title)
    level = level_text(title)
    if PROJECT_TITLE.search(title) or CRAFT_TITLE.search(title):
        return False
    # A marketing word inside a product name ("Salesforce Marketing Cloud") does not name the function.
    if (not ROLE.search(PRODUCT_NAMES.sub(' ', title)) or not SENIORITY.search(level) or JUNIOR.search(title) or FUTURE.search(title)
            or re.search(r'\bassistant\b', level, re.I) or re.search(r'\bproduct\s+(?:manager|management)\b', title, re.I)):
        return False
    function = title_function(title)
    if function == 'other' or re.search(r'employer brand|talent|recruit', title, re.I):
        return False
    # Growth or acquisition alone, or a title that names no function, still yields to another function's word.
    if function in (None, 'weak') and NOT_MARKETING.search(title) and not MARKETING_TITLE.search(title):
        return False
    return True


def near_miss(title):
    """A title that fails only for want of a level word or a marketing word; the employer's text may supply it."""
    title = clean_title(title)
    level = level_text(title)
    if JUNIOR.search(title) or re.search(r'\bassistant\b', level, re.I) or re.search(r'\bproduct\s+(?:manager|management)\b', title, re.I) or PROJECT_TITLE.search(title) or CRAFT_TITLE.search(title):
        return False
    if re.search(r'employer brand|talent|recruit', title, re.I) or FUTURE.search(title):
        return False
    has_role, has_level = bool(ROLE.search(PRODUCT_NAMES.sub(' ', title))), bool(SENIORITY.search(level))
    # A lone assistant manager is a stated level below manager, not a missing one.
    if not has_level and re.search(r'\bassistant\b', title, re.I):
        return False
    # A marketing word under another function's head ("Marketing Account Manager") is not a near miss.
    if has_role and title_function(title) == 'other':
        return False
    if has_level and not has_role:
        # "Engineering Manager", "Finance Director": the level word belongs to another function, so a marketing
        # role named in the text is a different opening.
        phrase = level_phrase(title)
        parts, position = title_parts(title)
        beside = ' '.join(parts[position]) if position is not None else title
        if phrase_function(phrase) == 'other' or NOT_MARKETING.search(beside):
            return False
    return has_role != has_level


def role_name_holds(name):
    """A captured name is a role name when it is short, eligible on its own, and its level word leads or ends it."""
    words = [word for word in re.findall(r"[\w&'\u2019/+-]+", name) if re.search(r'\w', word)]
    if not 1 < len(words) <= 8 or NOT_A_ROLE_NAME.search(name) or not title_eligible(name):
        return False
    if re.search(r'\b(?:regional|enterprise|account|commercial)\b', name, re.I) and not MARKETING_TITLE.search(name):
        return False
    return bool(SENIORITY.search(' '.join(words[:3])) or SENIORITY.search(' '.join(words[-3:])))


def named_role(title, description):
    """The role the employer names in its own hiring sentence, when the posting title alone falls just short.
    Where the employer only states that the opening extends to manager level, the posting title itself is returned."""
    if not description or title_eligible(title) or not near_miss(title):
        return None
    title = clean_title(title)
    if not IC_TITLE.search(title):
        text = expand(description)
        for match in NAMED_ROLE.finditer(text):
            # "We are not looking for a ...", "We are also hiring a ...": another opening, or none.
            if NEGATED.search(text[max(0, match.start() - 24):match.start()]):
                continue
            captured = ' '.join((match.group(1) or match.group(2) or '').split()).strip(' ,-\u2013\u2014')
            # "hiring a Marketing Director, a designer and two engineers" lists several openings.
            if SEVERAL_OPENINGS.search(captured):
                continue
            # "a hands-on, analytical Performance Marketing Manager": the name starts after the adjectives.
            for name in dict.fromkeys([re.sub(r'^(?:and|or)\s+', '', captured.rsplit(',', 1)[-1].strip(), flags=re.I), captured.split(',', 1)[0].strip(), captured]):
                if not name or not role_name_holds(name):
                    continue
                # A word for another function in the posting title stays binding unless the named role is plainly marketing.
                if NOT_MARKETING.search(title) and not MARKETING_TITLE.search(name):
                    continue
                return name
    if ROLE.search(title) and DUAL_LEVEL.search(description):
        return title
    return None


def confirmed_role(title, role_name):
    """A role name stored when the employer's full text was read still admits its posting once only the excerpt is left."""
    if not role_name or title_eligible(title) or not near_miss(title):
        return False
    return role_name == clean_title(title) or role_name_holds(role_name)


SENIOR_WORD = re.compile(r'\b(?:senior|staff|principal)\b', re.I)
CONTRIBUTOR_OUT = re.compile(r'\b(?:executive|associate|coordinator|trainee|apprentice|fellow|assistant)\b', re.I)


def contributor_title(title):
    """A marketing title with no level word: a specialist, strategist or marketer role. The user is open to these."""
    if re.search(r'\bassistant\b', clean_title(title), re.I):
        return False
    title = level_text(clean_title(title))
    if not ROLE.search(title) or SENIORITY.search(title) or JUNIOR.search(title) or FUTURE.search(title) or re.search(r'employer brand|talent|recruit', title, re.I):
        return False
    if re.search(r'\bproduct\s+(?:manager|management)\b', title, re.I) or PROJECT_TITLE.search(title) or CONTRIBUTOR_OUT.search(title) and not SENIOR_WORD.search(title):
        return False
    # An associate grade is a junior grade even with "senior" before it; "Associate Director" carries a level word and never reaches here.
    if re.search(r'\bassociate\b', title, re.I):
        return False
    # Without a level word there is less to go on, so any other function's word keeps the title out.
    return title_function(title) in ('marketing', 'weak') and not NOT_MARKETING.search(title)


def contributor_level(title, minimum):
    """An individual-contributor role counts when it is senior: by its title, or by the years the employer asks for."""
    return minimum >= 4 or bool(SENIOR_WORD.search(level_text(clean_title(title)))) and minimum in (0, 3)


def eligible(title, location, description, profile, role_name=None):
    if not title_eligible(title) and not named_role(title, description) and not confirmed_role(title, role_name) and not (profile.get('includeIndividualContributors') and contributor_title(title)):
        return False
    local_cities = [city for city in profile['locations'] if city != 'Fully remote India']
    if any(contains(location, city) or city == 'Bengaluru' and contains(location, 'Bangalore') for city in local_cities):
        return True
    if 'Fully remote India' not in profile['locations']:
        return False
    # A remote role open in many countries, India among them, is not an India role; the international lane holds it.
    if connectors.several_countries(location):
        return False
    if not re.search(r'\bindia\b', location, re.I) or not re.search(r'remote', location, re.I) or connectors.excludes_india(location):
        return False
    if re.search(r'\bhybrid\b|\bon.?site\b|\brelocat', location, re.I):
        return False
    return not re.search(r'(?:hybrid|onsite)\s+(?:role|position)', description, re.I) and not tied_to_a_place(description)


# A remote-India role that asks the person to live in India, or to know MS Office, is still a remote-India role.
TIES = re.compile(r'must|only|required to|need to', re.I)
PLACE_WORDS = re.compile(r'reside|relocat|office', re.I)
IN_INDIA = re.compile(r'\s+(?:anywhere\s+)?(?:with)?in\s+India\b(?![ \t]*(?:[,(/-][ \t]*(?:(?:in|near|at|preferably)[ \t]+)?|(?:in|near|at|preferably)[ \t]+)(?!Remote\b|IST\b)(?-i:[A-Z]))', re.I)
OFFICE_SOFTWARE = re.compile(r'\b(?:MS|Microsoft|Google|Open|Libre)[\s-]?$', re.I)


def tied_to_a_place(description):
    """True when the text asks the person to live in, move to or attend a place narrower than India."""
    for tie in TIES.finditer(description):
        for word in PLACE_WORDS.finditer(description, tie.end(), min(len(description), tie.end() + 52)):
            if '\n' in description[tie.end():word.start()] or word.start() - tie.end() > 45:
                break
            kind = word.group(0).lower()
            if kind == 'reside' and IN_INDIA.match(description, word.end()):
                continue
            if kind == 'office' and (OFFICE_SOFTWARE.search(description[max(0, word.start() - 12):word.start()]) or re.search(r'\bno (?:physical )?$', description[max(0, word.start() - 14):word.start()], re.I)):
                continue
            return True
    return False

SCOPE = re.compile('world[\\s-]?wide|\\bglobal\\b|anywhere(?! in (?!the world|india|asia|apac))|\\bAPAC\\b|\\bAPJ\\b|Asia.Pacific', re.I)
# A stated place or work-authorisation limit; the country code is case-sensitive so the pronoun 'us' is not a country,
# and each pattern stays inside one sentence.
PLACES = '(?:(?-i:\\bUSA?\\b|\\bU\\.S\\.(?:A\\.)?)|United States|North America|the Americas|Canada|United Kingdom|(?-i:\\bUK\\b|\\bEU\\b|\\bEMEA\\b|\\bLATAM\\b|\\bAMER\\b|\\bNAMER\\b)|Europe|Latin America|France|Germany|Netherlands|Spain|Poland|Ireland|Australia|Singapore|Japan|Mexico|Brazil)'
SCOPE_LIMITED = re.compile('(?:' + SCOPE.pattern + ')\\s*(?:\\(|[-\u2013:]\\s)\\s*(?:the\\s+)?' + PLACES + '(?![^)]*\\bindia\\b)|' + PLACES + '\\s*\\(\\s*(?:' + SCOPE.pattern + ')', re.I)
# The modal must govern a residency verb, or people and a place: "must be comfortable with account-based marketing" and
# "must have experience marketing to buyers in the United States" say nothing about where the person lives.
MODAL = re.compile('\\b(?:must|only|restricted to|required to|need to)\\b', re.I)
RESIDENCY = re.compile('\\bresid(?:e|es|ing|ents?|ency)\\b|\\blocated\\b|(?<![-\\w])based\\s+(?:in|within|out of|anywhere)\\b|\\blive\\s+in\\b|\\bauthori[sz]ed\\b|\\bcitizens?\\b', re.I)
CLAUSE = re.compile('[^.;\\n]{0,200}')
# "Teams located across time zones", "agencies based in the US": where the people the role works with are.
OTHER_PEOPLE = re.compile('\\b(?:teams|agencies|stakeholders|clients|customers|partners|colleagues|vendors|buyers|audiences)\\s+(?:(?:who|that|which)\\s+)?(?:are\\s+)?$', re.I)
# "Authorized to work in their country of residence" holds for everyone, wherever they live.
OWN_COUNTRY = re.compile('\\s+to\\s+work\\s+in\\s+(?:(?:your|their)\\s+(?:own\\s+|current\\s+|home\\s+)?(?:country|location)\\b|the\\s+country\\s+(?:of\\s+residence|(?:where|in\\s+which|from\\s+which)\\s+(?:you|they))\\b)', re.I)
RESTRICTION = re.compile('\\b(?:must|only|restricted to|required to|need to)\\b[^.;\\n]{0,30}?\\b(?:candidates?|applicants?|employees?|persons?|people|individuals)\\b[^.;\\n]{0,40}?\\b(?:in|within|from)\\s+(?:the\\s+)?' + PLACES +
                         '|\\b(?:position|role) (?:is )?based\\b[^.;\\n]{0,70}?' + PLACES, re.I)
RESTRICT_PLACE = re.compile('\\b(?:requires?|required|must|need(?:s|ed)?|should|have) (?:you |candidates? |applicants? )?(?:to )?be (?:based|located|residing|resident)\\b[^.\\n]{0,25}\\b(?:in|within)\\b[^.\\n]{0,25}?(?:(?-i:\\bUSA?\\b|\\bU\\.S\\.(?:A\\.)?)|United States|North America|the Americas|Canada|United Kingdom|(?-i:\\bUK\\b|\\bEU\\b|\\bEMEA\\b|\\bLATAM\\b|\\bAMER\\b|\\bNAMER\\b)|Europe|Latin America|France|Germany|Netherlands|Spain|Poland|Ireland|Australia|Singapore|Japan|Mexico|Brazil)|\\b(?:can|may) be based anywhere (?:in|within) (?:the )?(?:(?-i:\\bUSA?\\b|\\bU\\.S\\.(?:A\\.)?)|United States|North America|the Americas|Canada|United Kingdom|(?-i:\\bUK\\b|\\bEU\\b|\\bEMEA\\b|\\bLATAM\\b|\\bAMER\\b|\\bNAMER\\b)|Europe|Latin America|France|Germany|Netherlands|Spain|Poland|Ireland|Australia|Singapore|Japan|Mexico|Brazil)|\\bremote(?:ly)?,? (?:within|in|from|across|anywhere in|based in) (?:the )?(?:(?-i:\\bUSA?\\b|\\bU\\.S\\.(?:A\\.)?)|United States|North America|the Americas|Canada|United Kingdom|(?-i:\\bUK\\b|\\bEU\\b|\\bEMEA\\b|\\bLATAM\\b|\\bAMER\\b|\\bNAMER\\b)|Europe|Latin America|France|Germany|Netherlands|Spain|Poland|Ireland|Australia|Singapore|Japan|Mexico|Brazil)|\\b(?:open|available|limited|restricted) to (?:the )?(?:(?-i:\\bUSA?\\b|\\bU\\.S\\.(?:A\\.)?)|United States|North America|the Americas|Canada|United Kingdom|(?-i:\\bUK\\b|\\bEU\\b|\\bEMEA\\b|\\bLATAM\\b|\\bAMER\\b|\\bNAMER\\b)|Europe|Latin America|France|Germany|Netherlands|Spain|Poland|Ireland|Australia|Singapore|Japan|Mexico|Brazil)[^.\\n]{0,12}\\bonly\\b|\\b(?:work authori[sz]ation|authori[sz]ed to work|eligib\\w+ to work|right to work)\\b[^.\\n]{0,40}?(?:(?-i:\\bUSA?\\b|\\bU\\.S\\.(?:A\\.)?)|United States|North America|the Americas|Canada|United Kingdom|(?-i:\\bUK\\b|\\bEU\\b|\\bEMEA\\b|\\bLATAM\\b|\\bAMER\\b|\\bNAMER\\b)|Europe|Latin America|France|Germany|Netherlands|Spain|Poland|Ireland|Australia|Singapore|Japan|Mexico|Brazil)|(?:(?-i:\\bUSA?\\b|\\bU\\.S\\.(?:A\\.)?)|United States|North America|the Americas|Canada|United Kingdom|(?-i:\\bUK\\b|\\bEU\\b|\\bEMEA\\b|\\bLATAM\\b|\\bAMER\\b|\\bNAMER\\b)|Europe|Latin America|France|Germany|Netherlands|Spain|Poland|Ireland|Australia|Singapore|Japan|Mexico|Brazil) citizen(?:s|ship)?\\b', re.I)
NAMES_INDIA = re.compile('\\bindia\\b|\\basia\\b|\\bapac\\b|worldwide|anywhere in the world', re.I)
# India or APAC named as the place of a team, an office or a headquarters does not open the role to someone living there.
INDIA_ELSEWHERE = re.compile('\\b(?:teams?|offices?|colleagues|counterparts|engineers|developers|customers|clients|headquarters|hub)\\s+(?:(?:is|are|based|located)\\s+)?(?:in|across|from)\\s+(?:india|asia|apac)\\b'
                             '|\\b(?:our|the)\\s+(?:india|asia|apac)n?\\s+(?:headquarters|hq|hub|offices?|teams?)\\b|\\bsouth[- ]?east asia\\b', re.I)
# The legal notice every United States employer prints, and a condition for people who live there, limit nobody else.
NOTICE = re.compile("\\bE-?Verify\\b|\\bForm I-?9\\b|^\\W*If you(?:['\u2019]re| are) (?:based|located|residing|living) in\\b", re.I)
# "Our team works remotely across the US, Canada and Europe" describes colleagues.
COMPANY_SUBJECT = re.compile('\\b(?:we|our (?:[\\w-]+ )?(?:teams?|employees|people|company))\\s+(?:all\\s+)?(?:works?|operates?|collaborates?)\\s+(?:fully\\s+)?$', re.I)
SENTENCE_END = re.compile('[.!?](?=\\s+[A-Z0-9\\u2022*-]|\\s*$)|[\\n;]')
# A capitalised word or a known place: what follows "candidates in/from/across" names places only when it has one.
NAMES_A_PLACE = re.compile(PLACES + '|(?-i:\\b[A-Z][a-z]{2,})|\\bcountr|\\bregions?\\b|\\banywhere\\b|\\blocations?\\b|\\btime ?zones?\\b', re.I)
US_HOURS = re.compile('(?:able|availab\\w+|required|expected|need) to work (?:in |on |during )?(?:(?:US|Eastern|Pacific|EST|PST|ET|PT)\\b|U\\.S\\.)[^.]{0,20}(?:hours|time)', re.I)


def sentence_of(description, match):
    """The sentence that holds a match."""
    starts = [boundary.end() for boundary in SENTENCE_END.finditer(description, 0, match.start())]
    end = SENTENCE_END.search(description, match.end())
    return description[starts[-1] if starts else 0:end.start() if end else len(description)]


# The employer's own location line: "Location: US Remote", "Remote (US)", "Remote - United States", "US-based remote".
ELSEWHERE = '(?:(?-i:\\bUSA?\\b|\\bU\\.S\\.(?:A\\.)?|\\bUK\\b|\\bEU\\b|\\bEMEA\\b|\\bLATAM\\b)|United States|United Kingdom|North America|Europe|Canada)'
LOCATION_LINE = re.compile('\\blocation[ \\t]*:[ \\t]*\\n?[ \\t]*(?:remote[ \\t]*[(\\-\\u2013,]?[ \\t]*(?:in[ \\t]+)?(?:the[ \\t]+)?)?' + ELSEWHERE +
                           '|\\bremote[ \\t]*[(\\-\\u2013][ \\t]*' + ELSEWHERE + '|' + ELSEWHERE + '[- ]based,?[ \\t]+remote\\b', re.I)


def includes_india(sentence):
    """True when a sentence that limits the place names India, or a region that holds it, as one of the places."""
    return bool(NAMES_INDIA.search(INDIA_ELSEWHERE.sub(' ', sentence)))


def restricted_elsewhere(description):
    """True when the employer's text limits where the person may live or work to places that do not include India."""
    for match in LOCATION_LINE.finditer(description):
        # "Remote (US, India or Europe)" and "Location: Remote - Worldwide" keep India in; the rest of the line decides.
        if not re.search(r'india|asia|apac|worldwide|global|anywhere', description[match.start():match.end() + 30].split('\n')[0], re.I):
            return True
    for modal in MODAL.finditer(description):
        clause, origin = CLAUSE.match(description, modal.end()), modal.end()
        for match in RESIDENCY.finditer(description, modal.end(), clause.end()):
            if match.start() - origin > 45:
                break
            # A phrase about other people or about everyone's own country is passed over; the rest of the clause is still read.
            origin = match.end()
            if OTHER_PEOPLE.search(description[max(0, match.start() - 40):match.start()]) or match.group(0).lower().startswith('authori') and OWN_COUNTRY.match(description, match.end()):
                continue
            if not includes_india(sentence_of(description, match)):
                return True
    for pattern in (RESTRICTION, RESTRICT_PLACE):
        for match in pattern.finditer(description):
            sentence = sentence_of(description, match)
            if pattern is RESTRICT_PLACE and (NOTICE.search(sentence.lstrip()) or match.group(0).lower().startswith('remote') and COMPANY_SUBJECT.search(description[max(0, match.start() - 60):match.start()])):
                continue
            # India has to be named in the sentence that holds the limit, not somewhere nearby.
            if not includes_india(sentence):
                return True
    return False


def international_eligible(title, location, description, remote, profile, role_name=None):
    # Manager level and role family stay identical; only geography expands.
    if not eligible(title, 'Chennai', description, profile, role_name) or not remote:
        return False
    if re.search(r'\bhybrid\b|\bon.?site\b', location, re.I):
        return False
    scope = bool(SCOPE.search(location)) or connectors.several_countries(location)
    # "Anywhere (US)", "Australia (APAC)": the country beside the scope word is where the role is.
    if not scope or connectors.excludes_india(location) or SCOPE_LIMITED.search(location) and not connectors.several_countries(location):
        return False
    # A global company or a regional remit does not override a residency restriction.
    if restricted_elsewhere(description):
        return False
    for match in re.finditer(r'(?:this (?:role|position)|(?:applicants?|candidates?) (?:must|are required to|need to)).{0,55}(?:located|based|reside|authorized).{0,45}(?:United States|U\.S\.|United Kingdom|Canada|Australia|Singapore|Europe)', description, re.I):
        sentence = sentence_of(description, match)
        if not includes_india(sentence) and not NOTICE.search(sentence.lstrip()):
            return False
    if re.search(r"(?:not (?:available|open)|(?:cannot|can['\u2019]t|unable to|not able to|do not|don['\u2019]t) (?:currently )?(?:hire|employ)|excluding).{0,30}India", description, re.I):
        return False
    # "Open to candidates in the United States or Latin America" names the eligible places; India must be among them.
    for named in re.findall(r'(?:open to|accepting|considering|hiring|looking for) (?:candidates|applicants|people|talent) (?:based |located |residing |living )?(?:in|from|across|within) ([^.;\n]{3,120})', description, re.I):
        # "People from all backgrounds", "talent across marketing and sales": no place is named, so nothing is limited.
        if NAMES_A_PLACE.search(named) and not re.search(r'india|asia|apac|worldwide|global|anywhere|any (?:country|location)|all (?:countries|locations)', named, re.I):
            return False
    if US_HOURS.search(description):
        return False
    # "Based within UTC-6 to UTC+3" names a time-zone band; India (UTC+5:30) must fall inside it.
    for low, low_minutes, high, high_minutes in re.findall(r'UTC\s*([+\-−–]\s*\d{1,2})(?::(\d\d))?\s*(?:to|and|through|[-–—])\s*UTC\s*([+\-−–]\s*\d{1,2})(?::(\d\d))?', description):
        def offset(hours, minutes):
            text = re.sub(r'\s', '', hours).replace('−', '-').replace('–', '-')
            return (-1 if text.startswith('-') else 1) * (abs(int(text)) + int(minutes or 0) / 60)
        if not offset(low, low_minutes) <= 5.5 <= offset(high, high_minutes):
            return False
    return True


CLIENT_DEPARTMENT = re.compile(r'\bclient (?:services?|servicing|success|partner\w*)\b|\baccount (?:management|services?)\b|\bcustomer success\b|\bsales\b|\bbusiness development\b', re.I)


def search_lane(posting, profile):
    posting = dict(posting, title=clean_title(posting['title']))
    # A role name stored with a listed job stands in for the hiring sentence when only its excerpt is left.
    role_name = posting.get('roleName')
    department = posting.get('department', '') or ''
    # A department that itself names marketing ("Sales & Marketing", "Product Marketing") is a marketing department.
    names_marketing = bool(re.search(r'\bmarketing\b', department, re.I))
    # Filed by the employer under client servicing or selling: the role serves accounts, whatever marketing word its title holds.
    if CLIENT_DEPARTMENT.search(department) and not names_marketing:
        return None
    if re.search(r'\b(?:sales|engineering|recruiting|talent|human resources|people|product|business|design)\b', department, re.I) and not names_marketing and not MARKETING_TITLE.search(posting['title']):
        return None
    if re.search(r'\b(?:regional|enterprise|account|commercial)\b', posting['title'], re.I) and not MARKETING_TITLE.search(posting['title']):
        return None
    if eligible(posting['title'], posting['location'], posting['description'], profile, role_name):
        return 'primary'
    if international_eligible(posting['title'], posting['location'], posting['description'], posting.get('remote', False), profile, role_name):
        return 'international'
    return None


ROLE_EVIDENCE = re.compile(r"the employer's text names the role: (.+?)(?: \(manager scope stated\))?$")


def stored_role_name(job):
    """The employer-named role kept with a listed job; older records carry it only in their role-alignment evidence."""
    if job.get('roleName'):
        return job['roleName']
    for category in job.get('fit', {}).get('categories', []):
        found = ROLE_EVIDENCE.search(category.get('evidence', '')) if category.get('name') == 'Role alignment' else None
        if found:
            return clean_title(found.group(1))
    return None


LEVEL_WORDS = re.compile(r'\b(?:senior|sr|associate|assistant|deputy|general|staff|principal|lead|manager|head|of|director|[ase]?vp|vice[- ]president|president|[ad]?gm|chief|officer|cmo|regional|india|apac|global|and|&)\b', re.I)


def title_core(title):
    """Title with seniority, geography and punctuation removed: 'Head of Marketing - India' -> 'marketing'."""
    return ' '.join(LEVEL_WORDS.sub(' ', re.sub(r'[^\w&]+', ' ', title.replace('E-mail', 'email').replace('e-mail', 'email'))).split()).lower()


# Words after a general marketing title that name a specialism; any other words there are a business unit, a product or a code.
SPECIALISMS = OTHER_TOKENS | INHERITING_TOKENS | CORE_TOKENS | WEAK_TOKENS | {'field', 'event', 'events', 'partner', 'partners', 'community', 'pr', 'social', 'channel', 'channels', 'influencer', 'influencers', 'creator', 'creators', 'web',
                                                                             'website', 'customer', 'email', 'retail', 'trade', 'campaign', 'campaigns', 'media', 'copy', 'localization', 'localisation', 'ecommerce', 'commerce', 'video', 'corporate', 'digital', 'b2b', 'b2c',
                                                                             'crm', 'cro', 'aeo', 'geo', 'plg', 'gtm', 'inbound', 'outbound', 'offline', 'online', 'organic', 'affiliate', 'affiliates', 'retention', 'consumer', 'enterprise', 'industry', 'vertical', 'martech'}
TITLE_MARKERS = re.compile(r'\((?:[mwfdx]\s*/\s*)+[mwfdx]\)|\b(?:fully[- ])?remote\b|\bhybrid\b|\bcontract\b', re.I)


def alignment_title(title):
    """The title without what does not describe the work: "Head of Global Marketing_MPIN", "Marketing Director, Fermi Test Prep"."""
    title = TITLE_MARKERS.sub(' ', title)
    # Requisition formats join their fields with underscores; only the fields with a level or a marketing word are the title.
    fields = [field for field in title.split('_') if SENIORITY.search(expand(field)) or ROLE.search(field)]
    title = clean_title(' '.join(fields) or title)
    code = re.search(r'(?<=marketing)\s+((?-i:[A-Z]{3,6}))$', title, re.I)
    if code and code.group(1).lower() not in SPECIALISMS:
        title = title[:code.start()]
    parts = [part for part in TITLE_SPLIT.split(title) if part and part.strip()]
    level = next((part for part in parts if SENIORITY.search(part)), None)
    if level and title_core(level) == 'marketing' and not any(token in SPECIALISMS for part in parts if part is not level for token in title_tokens(part)):
        return level
    return title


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
    core = title_core(alignment_title(title))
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


# Every gap is bounded so a long run of whitespace cannot make the search slow; "120 years" is not "20 years".
YEARS = re.compile(r'(?<![\d.])(\d{1,2})(?:\.\d)?\s{0,3}\+?\s{0,3}(?:(?:[-–—]|to)\s{0,3}(\d{1,2})(?:\.\d)?\s{0,3}(\+)?)?\s{0,3}(?:years?|yrs?)\b(?!\s{0,3}(?:ago|back|old|in business|of (?:history|age|heritage|excellence)))', re.I)


HISTORY_BEFORE = re.compile(r'(?:for|in|over|nearly|almost|after)\s+(?:more than|over|nearly|almost|the (?:last|past))\s*$|(?:nearly|almost|last|past)\s*$', re.I)
# "20 years of growth" is history; "5 years of growth marketing experience" is an ask.
HISTORY_AFTER = re.compile(r'\s*(?:later\b|,?\s*(?:we|our)\b|of (?:innovation|history|heritage|excellence|age|experience in business|employment|tenure)\b'
                           r'|of (?:service|growth)\b(?!\s+(?:marketing|experience|hacking|leadership|strategy|roles?|and\b|or\b|/)))', re.I)
# "With over 20 years of experience, Acme is a leader in logistics": the sentence goes on to name the employer, not the reader.
COMPANY_YEARS_BEFORE = re.compile(r'(?:^|[.!?\n\u2022]\s*)With\s+(?:(?:more than|over|nearly|almost)\s+)?$')
COMPANY_YEARS_AFTER = re.compile(r'\s*of (?:[\w-]+\s+){0,3}(?:experience|expertise)\b[^.,;\n]{0,40},\s+(?!you\b|he\b|she\b|they\b|the (?:ideal|right|successful)\b|(?:this|the) (?:role|position|candidate)\b)(?:we|our|(?-i:[A-Z][\w&\'\u2019-]*)(?:\s+(?-i:[A-Z])[\w&\'\u2019-]*){0,3})\s+(?:is|are|has|have|helps?|serves?|provides?|offers?|delivers?|continues?)\b', re.I)
# A team or founder biography: "Jane Doe [CFO/Legal] • 25+ years in Finance", "Our founders bring 25+ years", "10+ years as CTO".
BIOGRAPHY_BEFORE = re.compile(r"\[[^\]\n]{2,40}\][\s\u2022*\u2013\u2014-]*$|\b(?:co-?founders?|founders?|founding team|leadership team)\s+(?:[\w']+\s+){0,3}$", re.I)
BIOGRAPHY_AFTER = re.compile(r'\s*as\s+(?:an?\s+|the\s+)?(?:co-?founder|founder|chief|(?-i:C[A-Z]O\b))', re.I)
# Company figures and benefits: "60 million users in 3 years", "in just 6 years", "vest over 4 years".
FIGURE_BEFORE = re.compile(r'\b(?:users|customers|clients|downloads|revenue|arr|countries|employees|people)\s+in\s+(?:just\s+|only\s+|under\s+)?$|\bin\s+(?:just|only|under|less than)\s+$|\bvest(?:s|ing|ed)?\s+(?:\w+\s+)?over\s+$', re.I)
ENTRY_LEVEL = re.compile(r'\b[0-2]\s{0,3}(?:[-–—]|to)\s{0,3}[1-3]\s{0,3}\+?\s{0,3}(?:years?|yrs?)\b', re.I)
# "Over the next 2-3 years", "a 1-2 year roadmap": a planning horizon. "2-3 years in a people-management role": part of a larger ask.
HORIZON_BEFORE = re.compile(r'\b(?:next|coming|last|past|first)\s+$', re.I)
HORIZON_AFTER = re.compile(r'\s*(?:roadmaps?|plans?|horizon|ahead|strategy|vision)\b', re.I)
MANAGEMENT_PART = re.compile(r'\s*(?:of |in )?(?:experience (?:in|of) )?(?:an? )?(?:people|team)[- ]?management\b', re.I)
CHANNELS = re.compile(r'\bcampaigns?\b|\bpaid (?:media|social|search)\b|\bseo\b|\bsem\b|\bppc\b|\bdemand gen(?:eration)?\b|\blead gen(?:eration)?\b|\bcontent marketing\b|\bemail\b|\blifecycle\b|\bfunnel\b|\bcac\b|\broas\b|\bad spend\b|\bperformance marketing\b|\bsocial media\b|\borganic\b|\bbrand\b', re.I)
SALES_WORK = re.compile(r'\b(?:field sales|b2b sales|inside sales|sales targets?|sales quota|own(?:ing)? (?:a )?quota|territory|cold call|business development|new business|consultative sell|revenue targets?|RFPs?\b|pitch(?:es|ing)? (?:to|for) (?:clients|prospects|new)|clos(?:e|ing) (?:deals|new (?:clients|business|accounts)))', re.I)


# The people named must be the object of the verb: "managing budgets and reporting to finance managers" manages no one.
# A verb inside a compound ("technology-led agency teams") is no verb, and "a product that teams enjoy" is not a team someone builds.
PEOPLE = re.compile(r"(?<![-\w])(?:managing|mentor(?:s|ing)?|coach(?:es|ing)?)\s+(?:(?:or|and)\s+\w+\s+)?(?:(?!\b(?:to|for|with|including|alongside|between|from)\b)[^.,;\n]){0,80}?\b(?:marketers|specialists|managers)\b"
                    r"|(?<![-\w])(?:manag(?:e|es|ing)|lead(?:s|ing)?|build(?:s|ing)?|grow(?:s|ing)?|hir(?:e|es|ing)|mentor(?:s|ing)?|coach(?:es|ing)?|develop(?:s|ing)?|supervis(?:e|es|ing)|handl(?:e|es|ed|ing))\s+(?:and\s+\w+\s+){0,2}(?:a|an|the|your|our)\s+(?:(?!(?:that|which|who|for|so|where|with|our|your|their|its)\b)[\w-]+\s+){0,3}teams?\b(?!\s+(?:meeting|player|spirit))"
                    r"|(?<![-\w])(?:manag(?:e|ed|ing)|lead(?:ing)?|led|mentor(?:ing)?|coach(?:ing)?)\s+(?:(?!(?:with|to|for|of|from|and|or|gen|generation)\b)[\w-]+\s+){0,2}teams\b(?!\s+(?:meetings?|players?))"
                    r"|\b(?:team|pod|squad) of \w+ (?:marketers|people|specialists|managers)|\bteam[- ]handling\b|\bpeople (?:management|manager|leader)|\bdirect reports?\b|\bmanaging (?:people|marketers|a team)|\bline manage", re.I)
# "You will not have direct reports" is a denial; "not only manage a team" is not.
DENIED = re.compile(r"(?:\b(?:no|not(?!\s+(?:only|just)\b)|never|without)\b|n['\u2019]t\b)[^.,;:\n]{0,30}$", re.I)
INDIVIDUAL = re.compile(r"\bindividual[- ]contributor\b|\bno (?:direct reports|(?:people|line|team)[- ]management)\b|\bnot have (?:any )?direct reports\b|\bwithout (?:any )?direct reports\b|\bIC role\b", re.I)
# "This is not an individual contributor role", "starting as an individual contributor", "moved from individual contributor".
NOT_INDIVIDUAL = re.compile(r"(?:\b(?:not|never|from|beyond|start(?:s|ing|ed)? (?:out )?as|began as|more than|rather than)\b|n['\u2019]t\b)[^.;\n]{0,30}$", re.I)
# The employer's text names the role at a lower level than its title: "As a Performance Marketing Specialist, you will".
# Group 1 is the whole name, group 2 its level word. Adjectives may stand before the name ("a detail-oriented and analytical Senior ... Specialist").
LOWER_LEVEL = re.compile(r"(?:\b(?:job title|role|position|designation)[ \t]*[:\u2013-][ \t]*|\b(?:looking for|hiring|seeking|join (?:us|our team) as|as)[ \t]+(?:a|an|our)[ \t]+)((?:(?!(?:to|of|with)\b)[\w&/-]+[ \t]+){0,8}?(specialist|analyst|executive|associate|coordinator))\b(?=\s*(?:[,.:;\n]|$|\s(?:to|who|you|with)\b))", re.I)
# The employer may also name the role as the subject of its own summary: "The Marketing Operations Analyst acts as a bridge ...".
# The verb must describe what the role does; "The Data Analyst will support you" describes a colleague.
OWN_NAME = re.compile(r"\bThe[ \t]+((?:[A-Z][\w&/-]*[ \t]+){1,5}(Specialist|Analyst|Executive|Associate|Coordinator))[ \t]+(?:acts|owns|leads|drives|manages|plays|ensures|works|partners|is responsible|will (?:own|lead|drive|manage|be responsible|act|play|work|partner))\b")
# At director level and above, "a seasoned marketing executive" is a senior leader, and a specialist named in the text is someone on the team.
DIRECTOR_UP = re.compile(r'\bdirector\b|\bhead\b|\b[ase]?vp\b|vice[- ]president|\bpresident\b|\bchief\b|\bcmo\b', re.I)
# Country and zone codes are matched in capitals only, so the pronoun in "help us shift budget" is not a country.
HOURS = re.compile(r"\b(?:night|evening|rotational|(?-i:US|UK|EST|PST))\s+shifts?\b(?!\s+(?:(?:are|is)\s+not\s+required|not\s+required|in|to|towards?|from|away)\b)|\bshift (?:timings?|hours)\b"
                   r"|\b\d{1,2}(?::\d\d)?\s*[ap]\.?m\.?\s*(?:to|[-\u2013\u2014])\s*\d{1,2}(?::\d\d)?\s*[ap]\.?m\.?\s*(?:IST|EST|ET|PST|PT|GMT|BST|CET)\b"
                   # Stated working hours without a zone code: "Work Timings: 5:30am to 2:30pm".
                   r"|\b(?:work(?:ing)?|shift|office|job|business)\s+(?:timings?|hours|time)\b[^.]{0,25}?\b\d{1,2}(?::\d\d)?\s*[ap]\.?m\.?\s*(?:to|[-\u2013\u2014])\s*\d{1,2}(?::\d\d)?\s*[ap]\.?m\b"
                   # "US timings", "EST hours", "the US time zone".
                   r"|(?-i:\b(?:US|UK|EST|PST|EMEA)\b)\s+(?:timings?|(?:working |business )?hours|time ?zones?)\b"
                   r"|\bworking[- ]hours?\s+overlap\b"
                   r"|(?<!\bno )\boverlap(?:ping)?\b[^.\n]{0,60}(?:(?-i:\b(?:EST|ET|PST|PT|CET|GMT|BST)\b)|\b(?:(?-i:US|UK)|Eastern|Pacific|European|American)\b[^.\n]{0,30}?\b(?:time|hours|team|teams|leadership|leaders|colleagues|counterparts|time ?zones?|mornings?|afternoons?|evenings?|working day)\b)", re.I)
# Travel the person is asked to do, not travel as an industry, a benefit or a company slogan.
TRAVEL = re.compile(r"\b\d{1,2}\s?%\s+(?:of (?:the|your) time\s+)?(?:(?:domestic|international|regional|overnight|business)\s+)?travel\b(?!\s+(?:industry|discount|allowance|insurance|brands?|compan\w+|tech\w*))"
                    r"|\btravel(?:l?ing)?\s*(?::|is|of|for|will be|requirements?:?)?\s*(?:roughly|about|around|approximately|up to|~|less than)\s*\d{1,2}\s?%"
                    r"|\b(?:periodic|occasional|frequent|regular|extensive|some)\s+(?:(?:domestic|international|regional|overnight|business)\s+)?travel\b(?!\s+(?:industry|discount|allowance|insurance|brands?|compan\w+|tech\w*|may not|(?:is )?not))"
                    r"|\b(?:willing(?:ness)?|able|ability|required|expected|need|ready|open|flexibility)\s+to\s+travel\b|\btravel(?:l?ing)?\s+(?:is\s+|may be\s+|will be\s+)?required\b", re.I)
NO_TRAVEL = re.compile(r"\b(?:no|not|never|without|don['\u2019]t)\b[^.;\n]{0,25}$", re.I)
# A limited or contract engagement of this role. "Contract roles are not eligible for benefits" is a general notice.
CONTRACT = re.compile(r"\bfixed[- ]term\b|\b(?:\d{1,2}|three|six|nine|twelve|eighteen)[- ]months?['\u2019]?\s+contract\b|\bcontract(?:ual)?\s+(?:role|position|basis|engagement)\b|\bcontract[- ]to[- ]hire\b|\b(?:contract|employment|engagement) type\s*:\s*(?:contract\b|temporary\b|[^.\n]{0,20}(?-i:B2B)\b)", re.I)
CONTRACT_FIELD = re.compile(r"\bcontract(?:or|ual)?\b|\btemporary\b|\bfixed[- ]?term\b", re.I)
OPTIONAL_HEADING = re.compile(r"nice[- ]to[- ]have|good[- ]to[- ]have|bonus points?|preferred (?:qualifications|skills|experience)|would be (?:a plus|great)|brownie points|plus points", re.I)
STRICT_HEADING = re.compile(r'non[- ]negotiables?|must[- ]haves?', re.I)
# A heading that ends a list of requirements.
SECTION_HEADING = re.compile(OPTIONAL_HEADING.pattern + r"|tools you(?:'|\u2019)?ll (?:use|work with)|tools you will (?:use|work with)|what we offer|\bbenefits\b|\bperks\b|why (?:join|you(?:'|\u2019)?ll love)|about (?:us|the company)", re.I)
REQUIRED_HEADING = re.compile(r"\brequirements?\b|\bqualifications\b|\brequired (?:skills|experience)\b|\bessentials?\b|must[- ]haves?|what you(?:'|\u2019)?ll (?:do|need|bring)|responsibilities|who you are|about you\b|what we(?:'|\u2019)?re looking for", re.I)


def heading(sentence):
    """The part of a sentence that can act as a section heading: the words before an early colon, or its opening words.
    "Experience with Tableau would be a plus." is a statement about one tool, not a heading for what follows."""
    head = sentence.split(':', 1)[0] if ':' in sentence[:50] else sentence
    return ' '.join(head.split()[:6])


def individual_role(description):
    """True when the employer calls the role an individual-contributor one, and not when it says the opposite."""
    return any(not NOT_INDIVIDUAL.search(description[max(0, match.start() - 40):match.start()]) for match in INDIVIDUAL.finditer(description))


def leads_people(description):
    """True when the employer's text gives the role people to manage, and does not say so only to deny it."""
    return any(not DENIED.search(description[max(0, match.start() - 40):match.start()]) for match in PEOPLE.finditer(description))


def lower_level_name(title, description):
    """The lower-level name the employer's text gives this role: (level word, name, whether the name is the role's own).
    The name is the role's own when it ends in the function words of the posting title: "Marketing Operations Analyst" for the
    posting "Marketing Operations Manager". Any other match stays a caution, as before."""
    title = clean_title(title)
    senior = bool(DIRECTOR_UP.search(title))
    wanted = {token for token in title_tokens(title) if token not in LEVEL_TOKENS and token not in QUALIFIERS and token not in JOINERS}
    caution = None
    for pattern in (OWN_NAME, LOWER_LEVEL):
        for match in pattern.finditer(description):
            words, level = match.group(1).split(), match.group(2).lower()
            # "a Marketing Manager and a content specialist" names a manager; a level word the title itself carries is no lower name.
            if SENIORITY.search(' '.join(words[:-1])) or re.search(level, title, re.I) or level == 'executive' and senior:
                continue
            while len(words) > 1 and not words[0][:1].isupper() and words[0].lower() not in wanted and words[0].lower() not in QUALIFIERS:
                words.pop(0)
            if not senior and wanted and wanted <= set(title_tokens(' '.join(words[:-1]))):
                return level, ' '.join(words), True
            if pattern is LOWER_LEVEL and not caution:
                caution = (level, ' '.join(words), False)
    return caution


def marketing_work(title, description):
    """A growth or acquisition title only counts when the employer's text describes marketing work, not selling."""
    mentions = len(re.findall(r'\bmarketing\b', description, re.I))
    if MARKETING_TITLE.search(title) or re.search(r'social media|content|brand|lifecycle|e-?mail|performance|organic', title, re.I):
        return True
    channels = len({match.lower() for match in CHANNELS.findall(description)})
    selling = len({match.group(0).lower() for match in SALES_WORK.finditer(description)})
    # A description that keeps returning to selling is a sales job, however often an agency's boilerplate says marketing.
    # One passing mention of new business in a text about paid media, SEO and email does not make it one.
    return (mentions >= 3 or mentions >= 2 and channels >= 2 or mentions and channels >= 3) and not (selling >= 2 and mentions < 5) and not (selling >= 3 and mentions < 3 * selling)


def other_years(description):
    """Where a number of years is a planning horizon, or a range of up to three years that only covers managing people."""
    return {match.start() for match in YEARS.finditer(description)
            if HORIZON_BEFORE.search(description[max(0, match.start() - 12):match.start()]) or HORIZON_AFTER.match(description, match.end())
            or 0 < int(match.group(2) or 0) <= 3 and MANAGEMENT_PART.match(description, match.end())}


def entry_level(description):
    """True when the employer asks for a range such as "0-2 years"; a horizon or a company figure in the same form is not an ask."""
    unrelated = other_years(description)
    return any(match.start() not in unrelated and not FIGURE_BEFORE.search(description[max(0, match.start() - 60):match.start()])
               for match in ENTRY_LEVEL.finditer(description))


def experience_range(description):
    """The employer's main experience ask: the largest stated minimum, with that range's upper bound if given."""
    best = (0, 0)
    biography = (0, 0)
    unrelated = other_years(description)
    for match in YEARS.finditer(description):
        before, after = description[max(0, match.start() - 60):match.start()], description[match.end():match.end() + 24]
        # "For more than 25 years, we have..." is the employer's history, not an ask.
        if HISTORY_BEFORE.search(before[-24:]) or HISTORY_AFTER.match(after) or FIGURE_BEFORE.search(before) or match.start() in unrelated:
            continue
        if COMPANY_YEARS_BEFORE.search(before) and COMPANY_YEARS_AFTER.match(description, match.end()):
            continue
        # Years in a biography of the team or the founders are theirs; the rest of a short biography line is too.
        if BIOGRAPHY_BEFORE.search(before) or BIOGRAPHY_AFTER.match(after):
            line_end = description.find('\n', match.end())
            biography = (match.start(), line_end if 0 <= line_end - match.start() <= 200 else match.end())
            continue
        if biography[0] <= match.start() < biography[1]:
            continue
        # "3-5+ years" is an open-ended ask, not a range that tops out at five.
        low, high = int(match.group(1)), 0 if match.group(3) else int(match.group(2) or 0)
        if 0 < low <= 25 and low > best[0]:
            best = (low, high if high > low else 0)
    return best


def posting_age_days(posted, now=None):
    try:
        day = dt.date.fromisoformat((posted or '')[:10])
    except ValueError:
        return None
    return ((now or dt.datetime.now(dt.timezone.utc)).date() - day).days


# Words that name a tool in one sense and something else in another.
# "MQL to SQL", "meeting-to-SQL rates": a sales-qualified lead, not the query language.
FUNNEL_SQL_BEFORE = re.compile(r'(?:\bMQLs?|\bSALs?|\bleads?|\bmeetings?|\bdemos?)\s*(?:/|-?\s*to\s*-?|\u2192|>|-)\s*$', re.I)
FUNNEL_SQL_AFTER = re.compile(r's?\s*(?:rates?|hand-?offs?|conversions?|stage|volume|targets?|to (?:closed|opportunit|SQO|deal|customer)|/\s*SQO|\u2192)', re.I)
# "needed to excel at your job", "you excel in ambiguity": the verb. "learn to love Excel" is a joke about the product, not an ask.
EXCEL_VERB_BEFORE = re.compile(r"\b(?:to|who|you|they|we|will|can|and|love|hate|tolerate)\s+$", re.I)
EXCEL_VERB_AFTER = re.compile(r'\s+(?:at|in|as|on|when|where|under)\b', re.I)
EXCEL_PRODUCT_BEFORE = re.compile(r'\b(?:ms|microsoft|advanced|in|using|with|of)\s+$', re.I)
# "Salesforce Ventures" is an investor; a tool named in a list of backers or customers is a company, not a requirement.
COMPANY_NAME_AFTER = re.compile(r'\s+(?:Ventures|Capital|Tower|Foundation|Labs|Park)\b')
# "We capture developer activity data from GitHub, docs and Docker installs": what the employer's product reads, not a tool for the role.
PRODUCT_SOURCE_BEFORE = re.compile(r'\b(?:we|our (?:platform|product|tool|software|app|system))\b[^.;\n]{0,120}\b(?:data|signals?|activity|events?)\b[^.;\n]{0,40}\bfrom\b[^.;\n]{0,80}$', re.I)
BACKERS_BEFORE = re.compile(r'\b(?:backed by|investors?(?: include| like| such as)?|funded by|funding from|raised from|customers (?:include|like)|clients (?:include|like)|trusted by)\b[^.;\n]{0,160}$', re.I)


def tool_named(text, term):
    """The place where the text names the tool itself, or None: not "MQL to SQL", not the verb in "excel at", not "Salesforce Ventures"."""
    for match in re.finditer(r'(?<!\w)' + re.escape(term) + r'(?!\w)', text, re.I):
        before, after = text[max(0, match.start() - 170):match.start()], text[match.end():match.end() + 40]
        if term == 'sql' and (FUNNEL_SQL_BEFORE.search(before[-20:]) or FUNNEL_SQL_AFTER.match(after)):
            continue
        if term == 'excel' and not EXCEL_PRODUCT_BEFORE.search(before[-12:]) and (EXCEL_VERB_AFTER.match(after) or EXCEL_VERB_BEFORE.search(before[-10:])):
            continue
        # "Our customers keep prompting us to move faster": the verb with its object.
        if term == 'prompting' and re.match(r'\s+(?:us|me|you|them|users?|customers?|people|teams?|an?|the|our|their)\b', after, re.I):
            continue
        if COMPANY_NAME_AFTER.match(after) or BACKERS_BEFORE.search(before) or PRODUCT_SOURCE_BEFORE.search(before):
            continue
        return match
    return None


# "Project lifecycle", "invoice lifecycle", "creator lifecycle" are other work; "lifecycle stages" and "lifecycle definitions" are CRM fields.
OTHER_LIFECYCLE = re.compile(r'\b(?:projects?|vendors?|suppliers?|invoices?|creators?|products?|assets?|contracts?|employees?|talent|launch|campaigns?|content|software|development|deals?|procurement|risk|data|brand)[\s-]+$', re.I)
LIFECYCLE_FIELD = re.compile(r'[\s-]+(?:stages?|definitions?|status(?:es)?|fields?|propert(?:y|ies))\b', re.I)
CUSTOMER_LIFECYCLE = re.compile(r'\b(?:customers?|users?|subscribers?|buyers?|players?|members?|based on|behaviou?r(?:al)?,?)[\s-]+(?:the\s+)?$', re.I)


def lifecycle_marketing(text):
    """True when "lifecycle" names lifecycle marketing somewhere in the text."""
    for match in re.finditer(r'(?<!\w)lifecycle(?!\w)', text, re.I):
        before = text[max(0, match.start() - 30):match.start()]
        if re.match(r'\s+(?:marketing|emails?|campaigns?|communications?|messaging|journeys?)\b', text[match.end():match.end() + 20], re.I):
            return True
        if not OTHER_LIFECYCLE.search(before) and (CUSTOMER_LIFECYCLE.search(before) or not LIFECYCLE_FIELD.match(text, match.end())):
            return True
    return False


def names_responsibility(text, term):
    return lifecycle_marketing(text) if term == 'lifecycle' else contains(text, term)


# What the employer makes or is. An AI tool the team uses, a CRM platform in a requirement or a client's industry says nothing about it.
SOFTWARE_EMPLOYER = re.compile(r"\bsaas\b|\bsoftware\b|\b(?:our|the company.s|an?|its) (?:[\w-]+ ){0,3}platform\b|\bplatform (?:company|that|for|to)\b|(?<!conversions )\bapis?\b|(?<!marketing )(?<!sales )(?<!service )\bcloud\b|\bfintech\b"
                               r"|\bAI.(?:platform|company)|\bAI.(?:powered|native|driven)\s+(?!(?:automations?|innovation|workflows?|tools?|or|and|growth|search|marketing|creative|project|insights?|content|teams?|thinkers?)\b)(?=\w)|technology company|tech company|product company", re.I)
TOOL_PLATFORM = re.compile(r'\b(?:automation|crm|esp|cdp|analytics tool|single|innovation|advertising|ads?)\s+platform$', re.I)
CLIENTS_BEFORE = re.compile(r'\b(?:for|to|with|helps?|serv(?:es?|ing))\s+(?:[\w-]+\s+){0,2}$', re.I)
CLIENTS_AFTER = re.compile(r'\s+(?:companies|brands|clients|firms|businesses|startups)\b', re.I)
SECTOR_LIST = re.compile(r'\b(?:insurance|e-?commerce|d2c|fmcg|healthtech|marketplace|consumer technology),?\s+$', re.I)


def software_employer(description):
    """True when the text describes the employer as a software or technology product company."""
    for match in SOFTWARE_EMPLOYER.finditer(description):
        word, before, after = match.group(0), description[max(0, match.start() - 60):match.start()], description[match.end():match.end() + 30]
        if TOOL_PLATFORM.search(word) or word.lower() in ('saas', 'software', 'fintech') and CLIENTS_BEFORE.search(before) and CLIENTS_AFTER.match(after):
            continue
        # "FMCG, D2C, fintech, e-commerce": the sectors a candidate may come from.
        if word.lower() == 'fintech' and SECTOR_LIST.search(before):
            continue
        return True
    return False


SOFTWARE_EVIDENCE = 'SaaS/software context in the description'


def align_industry(jobs):
    """One employer is one industry: when one of its postings describes a software company, its other listings say so too."""
    software = {job['company'] for job in jobs for part in job['fit'].get('categories', []) if part['name'] == 'Industry' and part['evidence'] == SOFTWARE_EVIDENCE}
    for job in jobs:
        for part in job['fit'].get('categories', []):
            if part['name'] == 'Industry' and job['company'] in software and part['points'] < part['weight']:
                job['fit']['total'] += part['weight'] - part['points']
                part.update(points=part['weight'], evidence="SaaS/software context in the employer's other listings")
    return jobs


def assess(posting, profile):
    description = posting['description']
    international = posting.get('lane') == 'international'
    if len(description.split()) < 100:
        return None
    matched = {label: [term for term in terms if names_responsibility(description, term)] for label, terms in profile['responsibilities'].items()}
    matched = {label: terms for label, terms in matched.items() if terms}
    # A word read in another sense ("creator lifecycle") earns no points, but it does not take a marketing role off the list.
    if not matched and not any(contains(description, term) for terms in profile['responsibilities'].values() for term in terms):
        return None
    tools = [label for label, terms in profile['tools'].items() if any(tool_named(description, term) for term in terms)]
    # "(e.g. Salesforce, Marketo)" is one sentence: the full stops of an abbreviation do not end it.
    sentences = re.split(r'(?<=[.!?])(?<!e\.g\.)(?<!i\.e\.)\s+|[\n;•]', description)
    missing = []
    # Everything after a "nice to have" heading stays optional until a requirements heading returns.
    optional, in_optional = set(), False
    for index, sentence in enumerate(sentences):
        if OPTIONAL_HEADING.search(heading(sentence)):
            in_optional = True
        elif REQUIRED_HEADING.search(heading(sentence)):
            in_optional = False
        if in_optional:
            optional.add(index)
    for tool in profile['unconfirmedTools']:
        for index, sentence in enumerate(sentences):
            place = tool_named(sentence, tool)
            if not place:
                continue
            # A preference counts when it stands beside the tool, not anywhere in a run-on paragraph.
            if index in optional or re.search(r'not required|nice.to.have|preferred|preferably|ideally|a (?:[\w-]+ )?plus\b|bonus|optional', sentence[max(0, place.start() - 250):place.end() + 60], re.I):
                continue
            # "Salesforce, HubSpot or similar systems" names a kind of tool, not this one.
            if re.search(r'^(?:[^.;]{0,40}|(?:\s*,\s*[\w +/&-]{1,30}){1,12},?\s*(?:and/)?)\bor (?:similar|equivalent|comparable|related)\b', sentence[place.end():], re.I):
                continue
            # "tools such as Braze" names an example, not a requirement.
            if re.search(r'(?:(?:such as|e\.g\.|for example|like)[^.;]{0,60}|\(e\.g\.[^.;()]{0,200})' + re.escape(tool), sentence, re.I):
                continue
            # Under a "Non-negotiable" or "Must-haves" heading every named tool is an ask, even in a list that never says "required".
            # There the alternative has to stand beside the tool ("Amplitude, Mixpanel or PostHog"), and a bracketed list gives examples.
            offset = description.find(sentence) + place.start()
            strict = max((found.end() for found in STRICT_HEADING.finditer(description, 0, offset)), default=None)
            later = max((found.start() for found in SECTION_HEADING.finditer(description, 0, offset)), default=-1)
            in_strict_section = strict is not None and later < strict and offset - strict < 1500
            if in_strict_section and re.search(r'\([^()]*[,/][^()]*$', sentence[:place.start()]) and ')' in sentence[place.end():place.end() + 80]:
                continue
            if not in_strict_section and not re.search(r'requir|must|proficien|hands.on|experience (?:with|in|using)|expertise', sentence, re.I):
                continue
            nearby = sentence[max(0, place.start() - 60):place.end() + 60] if in_strict_section else sentence
            accepted_alternative = re.search(r'\bor\b', nearby, re.I) and any(tool_named(nearby, term) for terms in profile['tools'].values() for term in terms)
            if not accepted_alternative:
                missing.append(tool)
                break
    # One line for every named requirement the CV does not establish, instead of one gap per tool.
    requirements = [f'Asks for {", ".join(missing)}; not established by the CV'] if missing else []
    minimum, ceiling = experience_range(description)
    # An ask such as "0-2 years" is an entry-level role whatever the title says.
    if minimum <= 2 and entry_level(description):
        return None
    role_name = named_role(posting['title'], description) or (posting.get('roleName') if confirmed_role(posting['title'], posting.get('roleName')) else None)
    if not marketing_work(role_name or clean_title(posting['title']), description):
        return None
    if minimum > profile['experienceYears']:
        requirements.append(f'Advertised {minimum}+ years exceeds the {profile["experienceYears"]} years documented through {profile["profileAsOf"]}; later experience needs confirmation')
    below_level = bool(ceiling and ceiling <= profile['experienceYears'] - 2)
    if below_level:
        requirements.append(f'Advertised range tops out at {ceiling} years; the role may sit below the confirmed manager-level scope')
    individual = individual_role(description)
    has_leadership = leads_people(description) and not individual
    if individual:
        requirements.append('The employer describes an individual-contributor role; no team to manage')
    elif not has_leadership:
        requirements.append('People-management responsibility is not established in this description')
    # Read from the posting title or the employer-named role, never from a constructed label.
    stated_scope = role_name == clean_title(posting['title'])
    is_adjacent_level = not SENIORITY.search(level_text(role_name or clean_title(posting['title'])))
    contributor = is_adjacent_level and not stated_scope and bool(profile.get('includeIndividualContributors')) and contributor_title(posting['title'])
    # An individual-contributor role is listed only when it is senior, by title or by the years asked.
    if contributor and not contributor_level(posting['title'], minimum):
        return None
    if is_adjacent_level:
        requirements.append('The title is below manager level; the employer states the scope extends to manager' if stated_scope else 'Individual-contributor title, below manager level' if contributor else 'Analyst/associate title may be below the confirmed manager-level scope')
    lower = lower_level_name(posting['title'], description)
    # The employer's own name for the role decides its level: under the contributor rule an analyst, or a specialist who is
    # not senior, is not listed whatever the posting title says.
    if lower and lower[2] and profile.get('includeIndividualContributors') and not (contributor_title(lower[1]) and contributor_level(lower[1], minimum)):
        return None
    named_lower = lower[0] if lower else None
    if named_lower:
        requirements.append(f'The description calls this {"an" if named_lower[0] in "aeiou" else "a"} {named_lower} role; it may sit below the confirmed manager-level scope')
    if HOURS.search(description):
        requirements.append('Working hours or a time-zone overlap are specified; check the shift before pursuing')
    if any(not NO_TRAVEL.search(description[max(0, match.start() - 30):match.start()]) for match in TRAVEL.finditer(description)):
        requirements.append('Travel is part of the role; check how often and where before pursuing')
    if re.search(r'independent contractor|contractor engagement', description, re.I):
        requirements.append('Independent-contractor engagement is stated; employment terms and benefits need confirmation')
    elif CONTRACT.search(description) or CONTRACT_FIELD.search(posting.get('employment') or '') and not re.search(r'permanent', posting.get('employment') or '', re.I):
        requirements.append('A fixed-term or contract engagement is stated; confirm the length, renewal and benefits')
    market = re.search(r'(?i:experience (?:with|in|marketing to) (?:the )?|marketing to |demand generation for (?:the )?)(US\b|U\.S\.|United States\b|North America[n]?\b|European\b|EMEA\b|UK\b)[^.\n]{0,12}(?:market|buyers|audience|customers)?', description)
    market_match = None
    if market:
        region = market.group(1).replace('U.S.', 'US')
        # International and US market work is confirmed by the user, so the ask counts as overlap, not a caution.
        if profile.get('marketsConfirmed'):
            market_match = f'{region}-market experience'
        else:
            requirements.append(f'Asks for {region}-market experience; confirm it against your own record')
    age = posting_age_days(posting.get('posted'))
    # A posting left up for more than two years is not a current opening.
    if age is not None and age > 730:
        return None
    if age is not None and age > 180:
        requirements.append(f'Posted {round(age / 30)} months ago; confirm the role is still being filled')
    if international:
        requirements.append('Worldwide/APAC remote scope is stated; confirm India engagement, working hours and location-specific pay before pursuing')
    names_tools = bool(tools or missing or any(tool_named(description, name) for name in ('hubspot', 'marketo', 'salesforce', 'ga4', 'google analytics', 'semrush', 'ahrefs', 'google ads', 'meta ads', 'linkedin ads', 'tableau', 'looker', 'sql')))
    industry = software_employer(description)
    alignment, alignment_evidence = role_alignment(role_name or posting['title'], profile)
    if stated_scope:
        alignment_evidence += '; the employer\'s text states that the scope extends to manager level'
    elif role_name:
        alignment_evidence += f'; the employer\'s text names the role: {role_name}'
    categories = [
        dict(name='Responsibilities', weight=30, points=round(30 * len(matched) / len(profile['responsibilities'])), evidence=', '.join(matched) or 'No responsibility from the profile is named'),
        dict(name='Role alignment', weight=15, points=alignment, evidence=alignment_evidence),
        # A listing that names no tools at all is neutral, not a mismatch.
        dict(name='Tools and analysis', weight=15, points=max(0, min(15, len(tools) * 4) - min(6, len(missing) * 2)) if names_tools else 6, evidence=(', '.join(tools) or 'Named tools are not established by the CV') + (f'; asks for {", ".join(missing)}' if missing else '') if names_tools else 'The listing names no specific tools; neutral'),
        dict(name='Experience and scope', weight=20, points=max(3, math.floor(0.5 + 18 - max(0, minimum - profile['experienceYears']) * 3 - (0 if has_leadership else 3) - (3 if contributor else 5 if is_adjacent_level or named_lower else 0) - (3 if below_level else 0))), evidence=f'{profile["experienceYears"]} documented years through {profile["profileAsOf"]}; manager-equivalent scope confirmed; employer asks for: {(str(minimum) + (f" to {ceiling}" if ceiling else "+") + " years") if minimum else "not stated"}'),
        dict(name='Industry', weight=10, points=10 if industry else 3, evidence=SOFTWARE_EVIDENCE if industry else 'Product/SaaS context needs confirmation'),
        dict(name='Location', weight=10, points=8 if international else 10, evidence=posting['location']),
    ]
    return dict(total=sum(category['points'] for category in categories), categories=categories, supported=list(matched) + tools + ([market_match] if market_match else []), gaps=list(dict.fromkeys(requirements)), salary='Not verified; target not set' if profile['minimumTotalCtcLpa'] is None else 'Annual total CTC not verified')


def reconcile(previous, confirmed, now, unread=frozenset()):
    # One vacancy can be seen under two addresses (boards.greenhouse.io, job-boards.greenhouse.io); its posting id is its identity.
    identity = lambda job: connectors.exact_key(job['url']) or job['url']
    merged = {}
    for job in sorted(previous, key=lambda job: str(job.get('lastConfirmedOpenAt') or '')):
        merged[identity(job)] = job
    for job in merged.values():
        # A role whose employer was not read in this scan keeps the state of its last read.
        if job['company'] not in unread:
            job['refreshState'] = 'Not returned in this scan; closure unconfirmed'
    for job in confirmed:
        merged[identity(job)] = job
    for job in merged.values():
        job['availability'] = 'confirmed' if is_fresh(job, now) else 'unconfirmed'
    return sorted(merged.values(), key=lambda job: (-job['fit']['total'], job['company'], job['title']))


def collect(board, profile):
    cfg = dict(allowedHosts=list(connectors.API_HOSTS | connectors.JOB_HOSTS), requestDelaySeconds=0.3, maxPageFetches=25, maxResponseBytes=24_000_000 if board['slug']=='openai' else 12_000_000)
    if board.get('host'):
        cfg['allowedHosts'].append(board['host'])
    return connectors.safe_collect(board, cfg, network)


def scan(root=ROOT, minimum_read=0.0):
    profile = json.loads((root / 'config/profile.json').read_text())
    boards = json.loads((root / 'config/sources.json').read_text())['boards']
    network.is_relevant = lambda title, location, description: eligible(title, location, description, profile) or international_eligible(title, location, description, bool(re.search(r'remote',location,re.I)), profile)
    connectors.relevant = lambda posting, _: search_lane(posting, profile) is not None
    network.ROLE = ROLE
    network.worth_reading = lambda posting: near_miss(posting['title']) and (ROLE.search(clean_title(posting['title'])) or re.search(r'marketing', posting.get('department', ''), re.I)) and eligible('Marketing Manager', posting['location'], '', profile)
    path = root / 'site/data/jobs.json'
    previous = json.loads(path.read_text()) if path.exists() else dict(jobs=[], observations=[])
    now = dt.datetime.now(dt.timezone.utc)
    stamp = now.isoformat(timespec='seconds')
    configuration_hash = hashlib.sha256(json.dumps([profile, boards, 'listing-qa-v29'], sort_keys=True).encode()).hexdigest()
    last = timestamp(previous.get('checkedAt'))
    if last and previous.get('configurationHash') == configuration_hash and 0 <= (now - last).total_seconds() < 25 * 60:
        print('Employer scan cooldown: existing evidence retained.')
        return previous
    confirmed, sources, unread = [], [], set()
    captured = {}
    earlier = {source['company']: source for source in previous.get('sources', [])}
    # Workday limits requests per caller, so its employers are read one after another inside a time budget,
    # least recently read first; the ones that do not fit wait for the next scan.
    slow = sorted((board for board in boards if board['kind'] == 'workday'), key=lambda board: earlier.get(board['company'], {}).get('checkedAt') or '')
    fast = [board for board in boards if board['kind'] != 'workday']
    connectors.workday.budget(WORKDAY_BUDGET_SECONDS)
    with ThreadPoolExecutor(max_workers=9) as pool:
        queued = pool.submit(lambda: [collect(board, profile) for board in slow])
        batches = list(pool.map(lambda board: collect(board, profile), fast)) + queued.result()
    for board, raw, selected, status in batches:
        if status == connectors.workday.DEFERRED:
            unread.add(board['company'])
            sources.append(earlier.get(board['company']) or dict(company=board['company'], kind=board['kind'], slug=board['slug'], status='Queued; not read yet', examined=0, relevant=0, checkedAt=None))
            continue
        sources.append(dict(company=board['company'], kind=board['kind'], slug=board['slug'], status=status, examined=len(raw), relevant=len(selected), checkedAt=stamp))
        for posting in selected:
            posting['lane'] = search_lane(posting, profile)
            fit = assess(posting, profile)
            if fit is None:
                continue
            role_name = named_role(posting['title'], posting['description'])
            confirmed.append(dict(id=hashlib.sha256(posting['url'].encode()).hexdigest()[:16], company=posting['company'], lane=posting['lane'], remote=posting['remote'], title=posting['title'], location=posting['location'], url=posting['url'], sourceUrl=posting['api'], descriptionHash=hashlib.sha256(posting['description'].encode()).hexdigest(), excerpt=' '.join(re.sub(r'\[https?://[^\]\s]+\]', ' ', posting['description']).split()[:80]), fit=fit, compensation=dict(posting.get('compensation',dict(pay=[],equity=[])),checkedAt=stamp), lastConfirmedOpenAt=stamp, refreshState='Exact employer application evidence checked', publishedAt=posting['posted'], **({'roleName': role_name} if role_name else {}), **({'capturedDescription': True} if posting.get('employerDescription') else {})))
            if posting.get('employerDescription'):
                captured[confirmed[-1]['id']] = posting['employerDescription']
    # A scan that could not reach the employers is not a check. Nothing is written, so the last real check keeps its
    # time, and the run fails so the watchdog retries and, after its budget, alerts.
    tried = [source for source in sources if source['company'] not in unread]
    read = sum(source['status'] in ('Complete', 'Search complete') for source in tried)
    if tried and read < minimum_read * len(tried):
        raise SystemExit(f'Only {read} of {len(tried)} employer feeds could be read; existing evidence retained.')
    # Search-scope changes remove excluded roles from results, without declaring closure.
    # The hiring sentence that admitted a role often lies beyond its excerpt, so the role name confirmed then is kept with the job.
    for job in previous.get('jobs', []):
        if stored_role_name(job) and not job.get('roleName'):
            job['roleName'] = stored_role_name(job)
    in_scope = [job for job in previous.get('jobs', []) if search_lane(dict(job, description=job.get('excerpt','')), profile) == job.get('lane','primary')]
    # A role from an employer that is no longer configured leaves the results too.
    configured = {board['company'] for board in boards}
    in_scope = [job for job in in_scope if job['company'] in configured]
    if previous.get('configurationHash') != configuration_hash:
        # After a rule change, a role the new rules did not select from a completely read feed leaves the results.
        complete = {source['company'] for source in sources if source['status'] in ('Complete', 'Search complete')} - unread
        selected = {job['url'] for job in confirmed}
        in_scope = [job for job in in_scope if job['url'] in selected or job['company'] not in complete]
    jobs = reconcile(in_scope, align_industry(confirmed), now, unread)
    # Employer text captured at scan time is published beside the roles, not inside them, so the first load stays light.
    descriptions_path = root / 'site/data/descriptions.json'
    kept = json.loads(descriptions_path.read_text()).get('descriptions', {}) if descriptions_path.exists() else {}
    descriptions = {}
    for job in jobs:
        text = captured.get(job['id']) or kept.get(job['id']) or job.get('employerDescription')
        job.pop('employerDescription', None)
        job.pop('capturedDescription', None)
        if text:
            descriptions[job['id']] = text
            job['capturedDescription'] = True
    count = sum(job['availability'] == 'confirmed' and job.get('lane','primary') == 'primary' for job in jobs)
    international_count = sum(job['availability'] == 'confirmed' and job.get('lane') == 'international' for job in jobs)
    observations = [sample for sample in previous.get('observations', []) if timestamp(sample['checkedAt']) and 0 <= (now - timestamp(sample['checkedAt'])).total_seconds() < 7 * 86400]
    failures = sum(source['status'] not in ('Complete', 'Search complete') and not source['status'].startswith('Queued') for source in sources)
    observations.append(dict(checkedAt=stamp, confirmed=count, internationalConfirmed=international_count, sourceFailures=failures))
    report = dict(schemaVersion=1, candidate='mr.x', checkedAt=stamp, configurationHash=configuration_hash, profile=profile, jobs=jobs, sources=sources, observations=observations, confirmedCount=count, internationalConfirmedCount=international_count, paidSearchCalls=0, scanDateIst=now.astimezone(IST).date().isoformat())
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n')
    descriptions_path.write_text(json.dumps(dict(schemaVersion=1, checkedAt=stamp, descriptions=descriptions), ensure_ascii=False, indent=1) + '\n')
    print(f'{count} primary and {international_count} global remote employer-confirmed roles; {failures} incomplete sources. No paid search used.')
    return report


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--root', type=Path, default=ROOT)
    parser.add_argument('--minimum-read', type=float, default=0.8)
    arguments = parser.parse_args()
    scan(arguments.root, arguments.minimum_read)
