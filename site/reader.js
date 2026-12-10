const apiHosts = new Set(['api.ashbyhq.com','api.lever.co','boards-api.greenhouse.io','api.smartrecruiters.com']);
const requests = new Map();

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
  if (['job-boards.greenhouse.io','boards.greenhouse.io'].includes(url.hostname) && greenhouse) return `greenhouse:${greenhouse[1]}:${greenhouse[2]}`;
  return `${url.hostname}${url.pathname.replace(/\/application\/?$/, '').replace(/\/$/, '')}`.toLowerCase();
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
    if (!row.absolute_url || identity(row.absolute_url) !== identity(job.url)) throw new Error('Employer identity changed');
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

export function safeDescription(html, plain = '') {
  if (!html) return `<p>${escapeText(plain).replace(/\n\n/g,'</p><p>').replace(/\n/g,'<br>')}</p>`;
  const template = document.createElement('template');
  template.innerHTML = html;
  // Greenhouse can return an entity-encoded document rather than literal tags.
  if (!template.content.querySelector('*') && /&lt;\/?(?:p|div|h[1-6]|ul|li)\b/i.test(html)) template.innerHTML = template.content.textContent;
  const forbidden = new Set(['SCRIPT','STYLE','IFRAME','OBJECT','EMBED','FORM','INPUT','BUTTON','TEXTAREA','SVG','MATH','IMG','VIDEO','AUDIO','LINK','META','NOSCRIPT']);
  const tags = new Set(['P','UL','OL','LI','STRONG','B','EM','I','BR','H1','H2','H3','H4','H5','H6','A','BLOCKQUOTE','TABLE','THEAD','TBODY','TR','TH','TD','HR']);
  const copy = node => {
    if (node.nodeType === 3) return document.createTextNode(node.textContent);
    const fragment = document.createDocumentFragment();
    if (node.nodeType !== 1 || forbidden.has(node.tagName)) return fragment;
    const element = tags.has(node.tagName) ? document.createElement(/^H[1-6]$/.test(node.tagName) ? 'h4' : node.tagName.toLowerCase()) : fragment;
    if (node.tagName === 'A') {
      try {
        const url = new URL(node.getAttribute('href'));
        if (url.protocol === 'https:' && !url.username && !url.password) {element.href=url.href;element.target='_blank';element.rel='noopener noreferrer nofollow';element.referrerPolicy='no-referrer';}
      } catch {}
    }
    for (const child of node.childNodes) element.append(copy(child));
    return element;
  };
  const result = document.createElement('div');
  for (const child of template.content.childNodes) result.append(copy(child));
  return result.innerHTML;
}

export function clearReaderCache() {requests.clear();}

export async function loadListing(job, fetcher = fetch) {
  // Kula and Workable listings are captured in full during the scan, so the reader shows that copy.
  if (job.employerDescription && /^https:\/\/(?:careers\.kula\.ai\/[\w-]+\/\d+-[\w-]+|apply\.workable\.com\/j\/[A-Z0-9]{6,16})$/.test(job.url) && job.sourceUrl === job.url) {
    const age = Date.now() - Date.parse(job.lastConfirmedOpenAt);
    if (!(age >= 0 && age < 48 * 3600 * 1000)) throw new Error('Employer description needs a fresh check');
    return job.employerDescription;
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
