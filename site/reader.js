const apiHosts = new Set(['api.ashbyhq.com','api.lever.co','boards-api.greenhouse.io','api.smartrecruiters.com']);
const requests = new Map();
let captured = null;

export class ListingUnavailableError extends Error {
  constructor(message) {super(message);this.name='ListingUnavailableError';}
}

export function sourceEndpoint(value) {
  const url = new URL(value);
  const paths = {
    'api.ashbyhq.com': /^\/posting-api\/job-board\/[\w-]+$/,
    'api.lever.co': /^\/v0\/postings\/[\w-]+\/[\w-]+$/,
    'boards-api.greenhouse.io': /^\/v1\/boards\/[\w-]+\/jobs\/\d+$/,
    'api.smartrecruiters.com': /^\/v1\/companies\/[\w-]+\/postings\/[\w-]+$/,
  };
  const allowedQuery = !url.search || (url.hostname === 'api.ashbyhq.com' && url.search === '?includeCompensation=true');
  if (url.protocol !== 'https:' || !apiHosts.has(url.hostname) || url.username || url.password || url.port || !allowedQuery || !paths[url.hostname].test(url.pathname)) throw new Error('Unapproved employer endpoint');
  return url.href;
}

function identity(value) {
  const url = new URL(value);
  const customBoards={'databricks.com':'databricks','www.mongodb.com':'mongodb','jobs.elastic.co':'elastic'};
  const ids=url.searchParams.getAll('gh_jid');
  if (customBoards[url.hostname] && ids.length && new Set(ids).size===1 && /^\d+$/.test(ids[0]) && !url.username && !url.password && url.protocol==='https:') return `greenhouse:${customBoards[url.hostname]}:${ids[0]}`;
  const greenhouse=url.pathname.match(/^\/([\w-]+)\/jobs\/(\d+)\/?$/);
  if (['job-boards.greenhouse.io','job-boards.eu.greenhouse.io','boards.greenhouse.io'].includes(url.hostname) && greenhouse) return `greenhouse:${greenhouse[1]}:${greenhouse[2]}`;
  return `${url.hostname}${url.pathname.replace(/\/application\/?$/, '').replace(/\/$/, '')}`.toLowerCase();
}

// A Greenhouse posting shown on the employer's own careers page: the role, its API route and the API's answer
// must all name the same board and posting, and the employer's address must carry exactly that posting id.
function ownPagePosting(job, row) {
  try {
    const page = new URL(job.url), api = new URL(job.sourceUrl), own = new URL(row.absolute_url);
    const hosted = page.pathname.match(/^\/([\w-]+)\/jobs\/(\d+)\/?$/), route = api.pathname.match(/^\/v1\/boards\/([\w-]+)\/jobs\/(\d+)$/);
    if (page.protocol !== 'https:' || page.username || page.password || page.port || !['job-boards.greenhouse.io','job-boards.eu.greenhouse.io','boards.greenhouse.io'].includes(page.hostname) || !hosted || !route) return false;
    if (hosted[1].toLowerCase() !== route[1].toLowerCase() || hosted[2] !== route[2]) return false;
    if (!['number','string'].includes(typeof row.id) || String(row.id) !== hosted[2]) return false;
    const ids = own.searchParams.getAll('gh_jid');
    return own.protocol === 'https:' && !!own.hostname && !own.username && !own.password && ids.length === 1 && ids[0] === hosted[2];
  } catch {return false;}
}

export function listingFromBlob(job, blob) {
  const host = new URL(sourceEndpoint(job.sourceUrl)).hostname;
  let row, html, plain = '', facts = [];
  if (host === 'api.ashbyhq.com') {
    row = blob.jobs?.find(item => item.jobUrl && identity(item.jobUrl) === identity(job.url) && item.isListed !== false);
    if (!row) throw new ListingUnavailableError('The employer no longer returns this exact listing');
    html = row.descriptionHtml;
    plain = row.descriptionPlain || '';
    const locations = [row.location, ...(row.secondaryLocations || []).map(item => item.location)].filter(Boolean);
    facts = [['Location', [...new Set(locations)].join(' · ')], ['Arrangement', row.workplaceType], ['Employment', ({FullTime:'Full time',PartTime:'Part time',Contract:'Contract',Temporary:'Temporary',Intern:'Internship'})[row.employmentType] || row.employmentType], ['Department', [...new Set([row.department,row.team].filter(Boolean))].join(' · ')], ['Published', row.publishedAt?.slice(0,10)], ['Published pay', row.compensation?.scrapeableCompensationSalarySummary || row.compensation?.compensationTierSummary]];
  } else if (host === 'api.lever.co') {
    row = blob;
    if (!row.hostedUrl || identity(row.hostedUrl) !== identity(job.url)) throw new Error('Employer identity changed');
    html = `${row.description || ''}${(row.lists || []).map(section => `<h3>${escapeText(section.text || '')}</h3>${section.content || ''}`).join('')}${row.additional || ''}`;
    plain = row.descriptionPlain || '';
    const pay = row.salaryRange;
    facts = [['Location', row.categories?.location], ['Arrangement', row.workplaceType], ['Employment', row.categories?.commitment], ['Department', row.categories?.department || row.categories?.team], ['Published pay', pay && [pay.currency,pay.min && Number(pay.min).toLocaleString('en-IN'),pay.max && '– '+Number(pay.max).toLocaleString('en-IN'),pay.interval].filter(Boolean).join(' ')]];
  } else if (host === 'boards-api.greenhouse.io') {
    row = blob;
    if (!row.absolute_url || (identity(row.absolute_url) !== identity(job.url) && !ownPagePosting(job,row))) throw new Error('Employer identity changed');
    html = row.content;
    facts = [['Location', row.location?.name], ['Department', row.departments?.map(item => item.name).join(' · ')], ['Updated', row.updated_at?.slice(0,10)], ['Published pay', row.pay_input_ranges?.map(pay => [pay.currency_type,pay.min_cents / 100,'–',pay.max_cents / 100,pay.title].filter(Boolean).join(' ')).join(' · ')]];
  } else {
    row = blob;
    if (String(row.id) !== new URL(job.url).pathname.split('/').pop().split('-')[0] || row.active !== true) throw new ListingUnavailableError('The employer no longer returns this exact listing');
    html = Object.values(row.jobAd?.sections || {}).map(section => section.text || '').join('');
    facts = [['Location', row.location?.fullLocation || row.location?.city], ['Employment', row.typeOfEmployment?.label], ['Department', row.department?.label], ['Published', row.releasedDate?.slice(0,10)]];
  }
  if (!html && !plain) throw new Error('No complete employer description returned');
  return {html:html || '', plain, facts:facts.filter(([,value]) => typeof value === 'string' && value.trim())};
}

export function escapeText(value) {
  return String(value ?? '').replace(/[&<>"']/g, character => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[character]));
}

const plainDescription = plain => `<p>${escapeText(plain).replace(/\n\n/g,'</p><p>').replace(/\n/g,'<br>')}</p>`;
const namedEntities = {amp:'&',lt:'<',gt:'>',quot:'"',apos:"'",nbsp:'\u00a0'};
function decodeEntities(value) {
  return value.replace(/&(?:#(\d{1,7})|#x([0-9a-f]{1,6})|(amp|lt|gt|quot|apos|nbsp));?/gi,(match,decimal,hex,name) => {
    if (name) return namedEntities[name.toLowerCase()];
    const code = decimal ? Number(decimal) : parseInt(hex,16);
    return code > 0 && code <= 0x10ffff && !(code >= 0xd800 && code <= 0xdfff) ? String.fromCodePoint(code) : '';
  });
}

// Elements whose content is raw text to the browser: everything up to the matching end tag is dropped unread.
const rawText = new Set(['script','style','textarea','title','iframe','noscript','xmp','noembed','noframes','plaintext']);
// Elements dropped together with everything inside them.
const dropped = new Set(['object','form','button','select','datalist','svg','math','video','audio','canvas','picture','template','head','applet','frameset','map','dialog']);
// Elements with no content that are dropped on their own (every <img> goes: the page allows no remote images).
const droppedVoid = new Set(['img','input','embed','link','meta','source','track','base','param','area','frame','option','optgroup']);
const kept = new Set(['p','ul','ol','li','strong','b','em','i','br','h4','a','blockquote','table','thead','tbody','tr','th','td','hr']);
const blocks = new Set(['p','h4','ul','ol','table','blockquote','hr']);
// Containers that are not kept as tags but still end a line in the employer's page.
const boundaries = new Set(['div','section','article','header','footer','main','aside','pre','address','figure','figcaption','dl','dt','dd']);
const inline = new Set(['strong','b','em','i','a']);
const tagPattern = /<(\/?)([a-z][a-z0-9:-]*)((?:[^>"']|"[^"]*"|'[^']*')*)>/iy;
const linkAttributes = ' target="_blank" rel="noopener noreferrer nofollow" referrerpolicy="no-referrer"';

function safeLink(attributes) {
  // The first href wins, as it does in a browser; only absolute https links without credentials survive.
  for (const [,name,double,single,bare] of attributes.matchAll(/([^\s"'=<>\/]+)(?:\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'>]+)))?/g)) {
    if (name.toLowerCase() !== 'href') continue;
    try {
      const url = new URL(decodeEntities(double ?? single ?? bare ?? '').trim());
      return url.protocol === 'https:' && !url.username && !url.password ? url.href : '';
    } catch {return '';}
  }
  return '';
}

// Rebuilds employer HTML from text alone, so nothing is ever parsed into the page before it is clean:
// the output holds only the tags written here, with no attributes beyond a checked link target.
function rebuild(html) {
  const open = [];
  let out = '', text = false, tags = 0, index = 0, skip = null, depth = 0;
  // `pending`: text has been written since the last tag that breaks the line. `gap`: a dropped container ended after
  // such text, so the next text starts on a new line (written only when more text follows, never at the end).
  let pending = false, gap = false;
  const closeTo = name => {
    const at = open.lastIndexOf(name);
    if (at < 0) return;
    while (open.length > at) {const closed = open.pop(); out += `</${closed}>`; if (!inline.has(closed)) pending = gap = false;}
  };
  while (index < html.length) {
    const next = html.indexOf('<',index);
    const chunk = html.slice(index,next < 0 ? html.length : next);
    if (chunk && !skip) {
      const solid = /\S/.test(chunk.replace(/&nbsp;?/gi,''));
      if (solid && gap) {out += '<br>'; gap = false;}
      out += chunk.replace(/</g,'&lt;').replace(/>/g,'&gt;');
      if (solid) text = pending = true;
    }
    if (next < 0) break;
    index = next;
    if (html.startsWith('<!--',index)) {const end = html.indexOf('-->',index + 4); index = end < 0 ? html.length : end + 3; continue;}
    if (/^<[!?]/.test(html.slice(index,index + 2))) {const end = html.indexOf('>',index); index = end < 0 ? html.length : end + 1; continue;}
    tagPattern.lastIndex = index;
    const match = tagPattern.exec(html);
    if (!match) {if (!skip) out += '&lt;'; index++; continue;}
    index += match[0].length;
    tags++;
    const closing = match[1] === '/', attributes = match[3];
    let name = match[2].toLowerCase();
    if (!closing && rawText.has(name)) {
      const ending = new RegExp(`</${name}`,'gi');
      ending.lastIndex = index;
      const end = name === 'plaintext' ? null : ending.exec(html);
      const after = end ? html.indexOf('>',end.index) : -1;
      index = after < 0 ? html.length : after + 1;
      continue;
    }
    if (skip) {
      if (name === skip && !(/\/\s*$/.test(attributes) && (name === 'svg' || name === 'math'))) depth += closing ? -1 : 1;
      if (!depth) skip = null;
      continue;
    }
    if (dropped.has(name)) {
      if (!closing && !(/\/\s*$/.test(attributes) && (name === 'svg' || name === 'math'))) {skip = name; depth = 1;}
      continue;
    }
    if (droppedVoid.has(name)) continue;
    if (/^h[1-6]$/.test(name)) name = 'h4';
    if (!kept.has(name)) {if (boundaries.has(name) && pending) {gap = true; pending = false;} continue;}
    if (closing) {if (name !== 'br' && name !== 'hr') closeTo(name); continue;}
    // A block start ends an open paragraph, as a browser would, unless a list item or cell sits between them.
    if (blocks.has(name) && open.lastIndexOf('p') > Math.max(...['li','td','th','blockquote'].map(inner => open.lastIndexOf(inner)))) closeTo('p');
    if (!inline.has(name)) pending = gap = false;
    else if (gap) {out += '<br>'; gap = false;}
    if (name === 'br' || name === 'hr') {out += `<${name}>`; continue;}
    if (name === 'a') {
      closeTo('a');
      const href = safeLink(attributes);
      if (!href) continue;
      out += `<a href="${escapeText(href)}"${linkAttributes}>`;
    } else {
      if (name === 'li' && open.at(-1) === 'li') closeTo('li');
      out += `<${name}>`;
    }
    open.push(name);
  }
  while (open.length) out += `</${open.pop()}>`;
  return {out,text,tags};
}

export function safeDescription(html, plain = '') {
  if (!html || typeof html !== 'string') return plainDescription(plain);
  let result = rebuild(html);
  // Greenhouse can return an entity-encoded document rather than literal tags.
  if (!result.tags && /&lt;\/?(?:p|div|h[1-6]|ul|li)\b/i.test(html)) result = rebuild(decodeEntities(html));
  return result.text || !plain ? result.out : plainDescription(plain);
}

function capturedPosting(job) {
  // Kula and Workable postings are their own source; Workday's source is its API on the same host, which no browser may read.
  if (/^https:\/\/(?:careers\.kula\.ai\/[\w-]+\/\d+-[\w-]+|apply\.workable\.com\/j\/[A-Z0-9]{6,16})$/.test(job.url)) return job.sourceUrl === job.url ? 'copy' : '';
  try {
    const url = new URL(job.url);
    if (url.protocol !== 'https:' || !/^[a-z0-9-]+\.wd\d+\.myworkdayjobs\.com$/.test(url.hostname) || url.username || url.password || url.port) return '';
    const source = new URL(job.sourceUrl);
    return source.protocol === 'https:' && source.hostname === url.hostname && !source.username && !source.password && !source.port && source.pathname.startsWith('/wday/cxs/') ? 'workday' : '';
  } catch {return '';}
}

function capturedDescriptions(fetcher) {
  if (!captured) {
    const request = (async () => {
      const controller = new AbortController();
      const timeout = setTimeout(() => controller.abort(),25000);
      try {
        // Revalidated on every use, so a newer file is always picked up and an unchanged one is not downloaded again.
        const response = await fetcher('data/descriptions.json',{signal:controller.signal,cache:'no-cache',credentials:'omit',referrerPolicy:'no-referrer',redirect:'error'});
        if (!response.ok) throw new Error('Captured descriptions request failed');
        const text = await response.text();
        if (text.length > 12_000_000) throw new Error('Captured descriptions exceed the reader limit');
        const payload = JSON.parse(text);
        const descriptions = payload?.descriptions;
        if (payload?.schemaVersion !== 1 || !descriptions || typeof descriptions !== 'object' || Array.isArray(descriptions)) throw new Error('Captured descriptions are not in the expected form');
        return descriptions;
      } finally {clearTimeout(timeout);}
    })();
    captured = request;
    request.catch(() => {if (captured === request) captured = null;});
  }
  return captured;
}

export function clearReaderCache() {requests.clear();captured = null;}

export async function loadListing(job, fetcher = fetch) {
  // Kula, Workable and Workday listings are captured in full during the scan, so the reader shows that copy.
  const posting = capturedPosting(job);
  if (posting === 'workday' && !job.capturedDescription) throw new Error('No employer description was captured for this listing');
  if (posting && job.capturedDescription) {
    const age = Date.now() - Date.parse(job.lastConfirmedOpenAt);
    if (!(age >= 0 && age < 48 * 3600 * 1000)) throw new Error('Employer description needs a fresh check');
    const descriptions = await capturedDescriptions(fetcher);
    if (typeof job.id !== 'string' || !Object.hasOwn(descriptions,job.id)) throw new ListingUnavailableError('No captured description exists for this listing');
    const entry = descriptions[job.id];
    const pairs = entry?.facts;
    if (!entry || typeof entry.html !== 'string' || typeof entry.plain !== 'string' || !(entry.html || entry.plain) || !Array.isArray(pairs) || !pairs.every(pair => Array.isArray(pair) && pair.length === 2 && pair.every(value => typeof value === 'string'))) throw new Error('Captured description is not in the expected form');
    return {html:entry.html,plain:entry.plain,facts:pairs.filter(([,value]) => value.trim()),captured:true};
  }
  const url = sourceEndpoint(job.sourceUrl);
  if (!requests.has(url)) {
    const request = (async () => {
      const controller = new AbortController();
      const timeout = setTimeout(() => controller.abort(),25000);
      try {
        const response = await fetcher(url,{signal:controller.signal,mode:'cors',credentials:'omit',referrerPolicy:'no-referrer',redirect:'error'});
        if (!response.ok) throw new Error('Employer request failed');
        const text = await response.text();
        if (text.length > (new URL(url).pathname.endsWith('/openai') ? 24_000_000 : 12_000_000)) throw new Error('Employer response exceeds the reader limit');
        return JSON.parse(text);
      } finally {clearTimeout(timeout);}
    })();
    requests.set(url,request);
    request.catch(() => {if(requests.get(url) === request) requests.delete(url);});
  }
  return listingFromBlob(job,await requests.get(url));
}
