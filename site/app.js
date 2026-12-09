import {isFresh, visibleJobs, loadSaved, reliability, groupJobs, availabilityNotice, postedLabel, newSinceLastVisit, loadPassed, triageProgress, decide} from './model.js';
import {loadListing, safeDescription, clearReaderCache, ListingUnavailableError} from './reader.js';

const $ = selector => document.querySelector(selector);
const escape = text => String(text ?? '').replace(/[&<>"']/g, character => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[character]));
const date = stamp => new Date(stamp).toLocaleString('en-IN', {timeZone:'Asia/Kolkata',day:'numeric',month:'short',hour:'numeric',minute:'2-digit'});
let research;
let companyResearch;
let view = 'jobs';
let storage;
try {storage = window.localStorage;} catch {storage = null;}
let saved = storage ? loadSaved(storage) : {};
let passed = loadPassed(storage);
let showPassed = false;
let logos = {};
let lastDecision = null;
const caughtUp = new Set();
const renderedViews = new Set();
const motion = () => window.matchMedia('(prefers-reduced-motion: no-preference)').matches;
const expanded = new Set();
let newRoles = new Set();
const companyExpanded = new Set();
const readerStates = new Map();
const viewFilters = new Map();
let toastTimer;
let readerGeneration = 0;

function toast(message, undo = false) {
  $('#toast').innerHTML = `<span>${escape(message)}</span>${undo ? '<button class="toast-action" data-undo>Undo <kbd>U</kbd></button>' : ''}`;
  $('#toast').classList.add('visible');
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => $('#toast').classList.remove('visible'), undo ? 6500 : 2600);
}

function persist(next) {
  try {
    if (!storage) throw new Error('Storage unavailable');
    storage.setItem('mr.x.saved', JSON.stringify(next.saved));
    storage.setItem('mr.x.passed', JSON.stringify(next.passed));
    saved = next.saved; passed = next.passed; updateCounts();
    return true;
  } catch {
    toast('This browser could not keep that decision. Check storage permissions.');
    return false;
  }
}

function monogram(company) {
  const words = company.replace(/[^\p{L}\p{N} ]/gu, ' ').trim().split(/\s+/);
  return ((words[0]?.[0] || '') + (words[1]?.[0] || '')).toUpperCase() || '·';
}

function logo(company) {
  const file = logos[company];
  return file && /^[a-z0-9-]+\.png$/.test(file)
    ? `<span class="logo"><img class="logo-img" src="logos/${escape(file)}" alt="" width="40" height="40" loading="lazy" decoding="async" data-monogram="${escape(monogram(company))}"></span>`
    : `<span class="logo monogram" aria-hidden="true">${escape(monogram(company))}</span>`;
}

function updateCounts() {
  const fresh = research.jobs.filter(job => isFresh(job));
  $('#nav-count').textContent = fresh.filter(job => (job.lane || 'primary') === 'primary').length;
  $('#international-count').textContent = fresh.filter(job => job.lane === 'international').length;
  $('#saved-count').textContent = fresh.filter(job => saved[job.id]).length || '';
}

function readerContent(job) {
  const state = readerStates.get(job.id);
  if (!state || state.status === 'loading') return '<p class="reader-status" role="status">Loading the complete employer listing…</p>';
  if (state.status === 'error') return `<p class="notice error">${state.unavailable ? 'This exact listing is missing from the current employer feed. Availability is unconfirmed; the vacancy is not marked closed.' : 'The employer listing could not be loaded here. Retry the request or check the employer page. A failed request does not establish closure.'} Your last verified match remains below.</p><button class="quiet-button" data-reader-retry="${escape(job.id)}">Retry employer listing</button>`;
  const details = state.content;
  return `<dl class="listing-facts">${details.facts.map(([label,value]) => `<div><dt>${escape(label)}</dt><dd>${escape(value)}</dd></div>`).join('')}</dl><p class="reader-provenance">${job.employerDescription ? 'Complete employer description captured during the scheduled scan.' : 'Loaded directly from the employer.'} Published pay, benefits, working hours and hiring steps appear below when the employer states them; missing terms remain unconfirmed.</p><div class="employer-description">${safeDescription(details.html,details.plain)}</div>${job.employerDescription ? `<p class="evidence-date">Employer text checked ${escape(date(job.lastConfirmedOpenAt))} IST. Updated by the hourly scan.</p>` : `<button class="quiet-button" data-reader-retry="${escape(job.id)}">Refresh employer text</button><p class="evidence-date">Employer text loaded ${escape(date(state.loadedAt))} IST. This does not update the scan's confirmation time.</p>`}`;
}

async function ensureReader(job, restoreFocus = false) {
  if (readerStates.has(job.id)) return;
  const generation = readerGeneration;
  readerStates.set(job.id,{status:'loading'});
  document.getElementById(`reader-${job.id}`)?.setAttribute('aria-busy','true');
  try {
    const content = await loadListing(job);
    if (generation !== readerGeneration) return;
    readerStates.set(job.id,{status:'ready',content,loadedAt:new Date().toISOString()});
  } catch (error) {
    if (generation !== readerGeneration) return;
    readerStates.set(job.id,{status:'error',unavailable:error instanceof ListingUnavailableError});
  }
  const notice=document.querySelector(`#role-${CSS.escape(job.id)} .availability-note`);
  if (notice) {notice.textContent=availabilityNotice(job,readerStates.get(job.id)?.unavailable);notice.hidden=!notice.textContent;}
  const target = document.getElementById(`reader-${job.id}`);
  if (target) {
    const shouldRestore = restoreFocus && document.activeElement === target;
    target.innerHTML = readerContent(job);
    target.setAttribute('aria-busy','false');
    if (shouldRestore) target.querySelector('[data-reader-retry]')?.focus({preventScroll:true});
  }
}

function sourceLinks(sources) {
  return sources.map(source => {
    try {
      const url = new URL(source.url);
      if (url.protocol !== 'https:' || url.username || url.password) return '';
      return `<a href="${escape(url.href)}" target="_blank" rel="noopener noreferrer">${escape(source.label)}</a>`;
    } catch {return '';}
  }).filter(Boolean).join(' · ');
}

function companyContext(job) {
  const company = companyResearch?.companies?.[job.company];
  if (!company) return `<details class="company-research" data-company-context="${escape(job.company)}"${companyExpanded.has(job.company) ? ' open' : ''}><summary><span class="research-title">Company research · ${escape(companyResearch ? 'not reviewed' : 'unavailable')}</span></summary><p>Company research ${companyResearch ? 'has not been prepared for this employer yet.' : 'could not be loaded. Choose Refresh listings to retry.'} Vacancy evidence remains available.</p></details>`;
  const age = Date.now() - new Date(companyResearch.reviewedAt).getTime();
  const stale = !Number.isFinite(age) || age < 0 || age >= 7 * 86400000;
  return `<details class="company-research" data-company-context="${escape(job.company)}"${companyExpanded.has(job.company) ? ' open' : ''}><summary><span class="research-title">Company research</span><span class="research-summary">Revenue, funding, reviews and news</span></summary><div class="company-context"><h3>About ${escape(job.company)}</h3><p class="research-date">Reviewed ${escape(date(companyResearch.reviewedAt))} IST${stale ? ' · Review is over 7 days old or has an invalid date; recheck before relying on it.' : ' · Public-source snapshot'}</p><p class="research-method">Company claims, financial estimates and anonymous reviews are labelled. Sources were checked separately from vacancy scans.</p><dl class="company-facts">${company.facts.map(fact => `<div><dt>${escape(fact.label)} <span>${escape(fact.status)}</span></dt><dd><p>${escape(fact.text)}</p>${fact.sources.length ? `<div class="research-sources">${sourceLinks(fact.sources)}</div>` : ''}</dd></div>`).join('')}</dl><h4>Recent news and dated context</h4>${company.news.length ? `<ul class="company-news">${company.news.map(item => `<li><time datetime="${escape(item.date)}">${escape(item.date)}</time><p>${escape(item.text)}</p>${sourceLinks([{label:item.source,url:item.url}])}</li>`).join('')}</ul>` : '<p>No independently matched material announcement from the 90-day news window was verified in this review. Older developments and review concerns appear above.</p>'}<details class="research-methodology"><summary>How this research was prepared</summary><p>${escape(companyResearch.methodology)}</p></details><h4>Questions for the recruiter</h4><p>Confirm the hiring entity, funded headcount, reporting line, team turnover and working hours. For equity, ask about the instrument, grant size, vesting, exercise cost and liquidity. A funding round does not establish an employee equity offer.</p><button class="quiet-button" data-close-research>Close company research</button></div></details>`;
}

function compensationContent(job) {
  const terms = job.compensation;
  return `<section class="compensation-details"><h3>Compensation and equity</h3><p>${terms?.pay?.length ? `Published pay: ${escape(terms.pay.join(' · '))}. Country, period, base versus total pay and applicability to this role must be confirmed.` : 'No numeric pay range was extracted from the employer listing. Total compensation is unconfirmed; unknown pay does not exclude this role.'}</p><p>${terms?.equity?.length ? terms.equity.map(item => `<strong>${escape(item.label)}</strong>: ${escape(item.evidence)}`).join('<br>') + '. Grant size, eligibility and terms need confirmation.' : 'No explicit ESOP, stock-option or RSU offer was identified in this vacancy. This means not stated, not that equity is unavailable.'}</p><p class="evidence-date">${terms?.checkedAt ? `Vacancy terms checked ${escape(date(terms.checkedAt))} IST. ` : ''}<a href="${escape(job.url)}" target="_blank" rel="noopener noreferrer">Employer source</a>. Tags describe published wording, not a verified offer.</p></section>`;
}

function roleDetails(job) {
  return `<div class="details-toolbar"><strong>${escape(job.title)}</strong><button class="quiet-button" data-close-role="${escape(job.id)}">Close details</button></div><div class="details-body">${compensationContent(job)}<div class="reader-heading"><h3>Employer listing</h3><a href="#match-${escape(job.id)}">Skip to match evidence</a></div><div id="reader-${escape(job.id)}" class="listing-reader">${readerContent(job)}</div><h3 id="match-${escape(job.id)}">Why this role surfaced</h3><ul><li>${escape(job.fit.supported.join(', '))} overlap with CV-supported experience.</li><li>Automated comparison of the full description; review the requirements and actual role scope.</li></ul><table class="breakdown"><thead><tr><th scope="col">Match component</th><th scope="col">Points</th><th scope="col">Evidence</th></tr></thead><tbody>${job.fit.categories.map(category => `<tr><th scope="row">${escape(category.name)}</th><td>${escape(category.points)}/${escape(category.weight)}</td><td>${escape(category.evidence)}</td></tr>`).join('')}</tbody></table><h3>Confirm before pursuing</h3><ul>${(job.fit.gaps.length ? job.fit.gaps : ['No additional named gaps were detected by these rules; independently review the full requirements.']).map(gap => `<li>${escape(gap)}</li>`).join('')}<li>Annual total compensation, working hours and team culture are not verified.</li></ul><div class="reader-end"><button class="quiet-button" data-close-role="${escape(job.id)}">Close role details</button><a href="${escape(job.url)}" target="_blank" rel="noopener noreferrer">Open employer page</a></div><p class="evidence-date">Exact application evidence checked ${escape(date(job.lastConfirmedOpenAt))} IST. ${escape(job.refreshState)}. Confirmations expire after 48 hours.</p></div>`;
}

function jobRow(job) {
  const isExpanded = expanded.has(job.id);
  const isSaved = Boolean(saved[job.id]);
  const isPassed = !isSaved && Boolean(passed[job.id]);
  const notice=availabilityNotice(job,readerStates.get(job.id)?.unavailable);
  const highlights = [job.location, postedLabel(job),
    `Experience overlap: ${job.fit.supported.slice(0,3).join(', ') || 'Review the match evidence'}`,
    `Pay: ${job.compensation?.pay?.join(' · ') || 'range not stated'}`,
    `Check: ${job.fit.gaps[0] || 'team scope, working hours and compensation'}`];
  return `<article class="job${isExpanded ? ' is-open' : ''}${isPassed ? ' is-passed' : ''}" id="role-${escape(job.id)}" data-job-id="${escape(job.id)}"><div class="job-summary"><p class="availability-note" role="status"${notice ? '' : ' hidden'}>${escape(notice)}</p>${isPassed ? '<span class="tag passed-tag">Passed</span>' : newRoles.has(job.id) ? '<span class="tag new-tag">New since your last visit</span>' : ''}<h3><button class="role-open" data-details="${escape(job.id)}" aria-label="Read ${escape(job.title)} at ${escape(job.company)}" aria-expanded="${isExpanded}" aria-controls="detail-${escape(job.id)}">${escape(job.title)}</button></h3><span class="role-score">${escape(job.fit.total)}% <span>evidence match</span></span><ul class="role-highlights">${highlights.map(item => `<li>${escape(item)}</li>`).join('')}${job.lane === 'international' ? '<li>Global remote; confirm India engagement and working hours</li>' : ''}</ul>${job.compensation?.equity?.length ? `<div class="tags">${job.compensation.equity.map(item => `<span class="tag equity-tag">${escape(item.label)} · listing</span>`).join('')}</div>` : ''}<div class="row-actions"><span class="read-label" aria-hidden="true">${isExpanded ? 'Hide role details' : 'Read role details'} <svg viewBox="0 0 24 24"><path d="m8 10 4 4 4-4"/></svg></span><span class="decision">${view === 'saved' ? '' : isPassed ? `<button class="pass" data-restore="${escape(job.id)}" aria-label="Restore ${escape(job.title)} at ${escape(job.company)}">Restore</button>` : `<button class="pass" data-pass="${escape(job.id)}" aria-label="Pass on ${escape(job.title)} at ${escape(job.company)}">Pass</button>`}<button class="save" data-save="${escape(job.id)}" aria-pressed="${isSaved}" aria-label="${isSaved ? 'Unsave' : 'Save'} ${escape(job.title)} at ${escape(job.company)}">${isSaved ? 'Saved' : 'Save role'}</button></span></div></div><section class="details" id="detail-${escape(job.id)}"${isExpanded ? '' : ' hidden'}>${isExpanded ? roleDetails(job) : ''}</section></article>`;
}

function companyGroup(group) {
  const example = group.jobs[0];
  return `<section class="company-group" aria-label="${escape(group.company)} roles"><header class="company-header"><h2>${logo(group.company)}<span>${escape(group.company)}</span></h2><span>${group.jobs.length} role${group.jobs.length===1 ? '' : 's'}</span></header>${companyContext(example)}<div class="company-roles">${group.jobs.map(jobRow).join('')}</div></section>`;
}

function toggleRole(id, close = false) {
  const job = research.jobs.find(item => item.id === id);
  const card = document.getElementById(`role-${id}`);
  if (!job || !card) return;
  const section = document.getElementById(`detail-${id}`);
  const open = !close && !expanded.has(id);
  if (open) expanded.add(id); else expanded.delete(id);
  card.classList.toggle('is-open',open);
  section.hidden = !open;
  const control = card.querySelector('[data-details]');
  control.setAttribute('aria-expanded',String(open));
  card.querySelector('.read-label').innerHTML = `${open ? 'Hide role details' : 'Read role details'} <svg viewBox="0 0 24 24" aria-hidden="true"><path d="m8 10 4 4 4-4"/></svg>`;
  if (open) {
    if (!section.innerHTML) section.innerHTML = roleDetails(job);
    ensureReader(job);
  } else if (close) {
    card.scrollIntoView({block:'start',behavior:'instant'});
    control.focus({preventScroll:true});
  }
}

function renderJobs() {
  const filters = {query:$('#search').value, location:view === 'international' ? 'all' : $('#location').value, minimum:Number($('#minimum').value), sort:$('#sort').value, passed, showPassed, savedOnly:view === 'saved', lane:view === 'international' ? 'international' : view === 'saved' ? null : 'primary'};
  const jobs = visibleJobs(research.jobs, filters, saved);
  const fresh = research.jobs.filter(job => isFresh(job) && (!filters.lane || (job.lane || 'primary') === filters.lane)).length;
  const progress = triageProgress(research.jobs, filters.lane, saved, passed);
  const filtered = Boolean(filters.query.trim()) || filters.location !== 'all' || filters.minimum > 0;
  // The completion moment plays only when the last decision is made in this session, never on load.
  const arriving = progress.done && renderedViews.has(view) && !caughtUp.has(view);
  renderedViews.add(view);
  if (progress.done) caughtUp.add(view); else caughtUp.delete(view);
  const triage = view === 'saved' || !progress.total ? '' : `<div class="triage"><div class="triage-count"><strong>${progress.reviewed} of ${progress.total} reviewed</strong><span>${progress.kept} saved · ${progress.skipped} passed</span>${progress.skipped ? `<button class="text-button" data-show-passed aria-pressed="${showPassed}">${showPassed ? 'Hide passed roles' : `Show ${progress.skipped} passed`}</button>` : ''}</div><progress max="${progress.total}" value="${progress.reviewed}" aria-label="Roles reviewed in ${view === 'international' ? 'Global remote' : 'Discover'}">${progress.reviewed} of ${progress.total}</progress></div>`;
  const place = view === 'international' ? 'Global remote' : 'Discover';
  const done = `<div class="caught-up${arriving ? ' arrive' : ''}"><svg class="done-mark" viewBox="0 0 48 48" aria-hidden="true"><circle cx="24" cy="24" r="21"/><path d="m15 25 6 6 12-13"/></svg><h2>That’s every role in ${place}.</h2><p>${progress.kept} saved for a closer look, ${progress.skipped} passed. Employers are checked every hour; anything new comes back here marked New.</p><div class="caught-up-actions">${progress.kept ? `<button class="quiet-button" data-view="saved">Review ${progress.kept} saved role${progress.kept === 1 ? '' : 's'}</button>` : ''}<button class="quiet-button" data-show-passed aria-pressed="false">Show passed roles</button></div></div>`;
  $('#content').innerHTML = (view === 'international' ? '<p class="notice">A separate search for worldwide and APAC remote roles open to India. Manager level and above. India engagement, time-zone requirements and country-specific pay still need confirmation. Chennai, Bengaluru and India-specific results stay in Discover.</p>' : '') + `<div class="summary" role="status"><span><strong>${!jobs.length && progress.done && !filtered && view !== 'saved' ? `All ${progress.total} roles reviewed` : `${jobs.length} ${view === 'saved' ? 'saved' : 'matching'} role${jobs.length === 1 ? '' : 's'}`}</strong> · ${fresh} confirmed within 48h</span><span>Companies ordered by ${filters.sort === 'newest' ? 'newest posting' : 'best evidence match'}${newRoles.size ? ` · ${[...newRoles].filter(id => jobs.some(job => job.id === id)).length} new since your last visit` : ''} · <button class="text-button" data-view="sources">${research.sources.length} employer feeds</button></span></div>` + triage + (!jobs.length && progress.done && !filtered && view !== 'saved' ? done : jobs.length ? `<div class="company-list">${groupJobs(jobs, filters.sort).map(companyGroup).join('')}</div>` : `<div class="empty"><h2>${view === 'saved' ? 'Your shortlist starts here.' : 'No roles match these filters.'}</h2><p>${view === 'saved' ? 'Save a role from Discover to return to its evidence and employer listing.' : (progress.skipped && !showPassed ? `${progress.skipped} passed role${progress.skipped === 1 ? ' is' : 's are'} hidden and may match. Try a broader title, remove a filter or show passed roles.` : 'Try a broader title or remove the match filter. Only roles confirmed within the last 48 hours appear here.')}</p>${view !== 'saved' && progress.skipped && !showPassed ? '<button class="quiet-button" data-show-passed aria-pressed="false">Show passed roles</button> ' : ''}<button class="quiet-button" data-reset>${view === 'saved' ? 'Browse current roles' : 'Clear filters'}</button></div>`);
  for (const job of jobs) if (expanded.has(job.id)) ensureReader(job);
}

function weightSummary() {
  const categories = research.jobs.find(job => job.fit?.categories?.length)?.fit.categories || [];
  if (!categories.length) return 'Each role is scored on responsibilities, role alignment, tools, experience, industry and location.';
  const parts = categories.map(category => `${category.name.toLowerCase()} ${category.weight}`);
  return `Out of 100 points: ${parts.slice(0, -1).join(', ')} and ${parts.at(-1)}.`;
}

function renderProfile() {
  const profile = research.profile;
  $('#content').innerHTML = `<section class="document"><h2>A search shaped around mr.x.</h2><dl class="fact-list"><dt>Primary focus</dt><dd>Manager level and above: digital marketing, demand generation, growth, Head of Marketing and marketing director roles</dd><dt>Employer preference</dt><dd>${escape(profile.employerPreference)}</dd><dt>Locations</dt><dd>${escape(profile.locations.join(' · '))}${profile.locationPreferenceConfirmed ? '' : ' (provisional)'}</dd><dt>Pay target</dt><dd>${profile.minimumTotalCtcLpa === null ? 'Open. No salary threshold has been assumed.' : `₹${escape(profile.minimumTotalCtcLpa)}L annual total CTC`}</dd><dt>Documented experience</dt><dd>${escape(profile.experienceYears)} years through June 2026. Manager-level responsibility confirmed. Later experience needs confirmation.</dd></dl><h3>CV-supported capabilities</h3><p>${escape(Object.keys(profile.responsibilities).join(' · '))}</p><h3>Named tools</h3><p>${escape(Object.values(profile.tools).flat().join(' · '))}</p><h3>How matching works</h3><p>${escape(weightSummary())} Role alignment rewards titles naming the growth, demand, performance, paid or organic focus and downranks other specialisms such as product or field marketing without hiding them. Scores use full employer descriptions and the supplied CV evidence. Missing tools remain gaps; unknown salary never causes rejection. These are evidence heuristics, not interview probabilities or independent Career Ops ratings.</p><h3>What stays out</h3><p>The source CV, real name, contact details, education history and identifying employment history are excluded from this app and its public build. No application, message or resume upload happens here. Saved roles stay in this browser.</p></section>`;
}

function renderSources() {
  const observed = reliability(research.observations);
  const failures = research.sources.filter(source => !['Complete','Search complete'].includes(source.status)).length;
  const careerChecks = (companyResearch?.careerChecks || []).map(check => `<li><h3>${escape(check.company)} <span>${escape(check.status)}</span></h3><p>${escape(check.note)}</p><p class="research-date">Manual review: ${escape(check.checkedAt)} · ${sourceLinks([{label:'Official career source',url:check.url}])}</p></li>`).join('');
  $('#content').innerHTML = `<p class="notice">${observed.days}/${observed.required} real IST days observed. ${failures} incomplete source${failures === 1 ? '' : 's'} in the latest scan. An unavailable source never establishes that a role is closed. Paid search calls: ${research.paidSearchCalls}.</p><h2>Hourly employer feeds</h2><p class="notice">Includes OpenAI, Anthropic, Cloudflare, Databricks, MongoDB, GitLab, Figma and Notion. A completed check can return zero eligible roles. Company reputation does not establish pay; only vacancy-specific published terms appear on roles.</p><div class="table-wrap"><table class="sources-table"><thead><tr><th scope="col">Employer</th><th scope="col">Latest check</th><th scope="col">Postings read</th><th scope="col">Eligible roles</th></tr></thead><tbody>${research.sources.map(source => `<tr><th scope="row">${escape(source.company)}</th><td class="${['Complete','Search complete'].includes(source.status) ? '' : 'source-problem'}">${escape(source.status)}</td><td>${source.examined}</td><td>${source.relevant}</td></tr>`).join('')}</tbody></table></div><p class="notice">Research checked ${escape(date(research.checkedAt))} IST. Seven calendar days cannot be certified on day one. Discovery status does not prove that a hosting deployment succeeded.</p><h2>Other major employers</h2><p>These career systems need separate checks. The notes below are dated manual observations, not hourly coverage or confirmed matches.</p><ul class="career-checks">${careerChecks || '<li>Manual career checks are unavailable. Choose Refresh listings to retry.</li>'}</ul>`;
}

function switchView(next) {
  if (['jobs','saved','international'].includes(view)) viewFilters.set(view,{query:$('#search').value,location:$('#location').value,minimum:$('#minimum').value,sort:$('#sort').value});
  view=next;
  const filters=viewFilters.get(view) || {query:'',location:'all',minimum:'0',sort:'match'};
  $('#search').value=filters.query;$('#location').value=filters.location;$('#minimum').value=filters.minimum;$('#sort').value=filters.sort;
  render();
  window.scrollTo({top:0,behavior:'instant'});
  $('#heading').tabIndex=-1;$('#heading').focus({preventScroll:true});
}

function render() {
  if (!research) return;
  const labels = {international:['Global remote','A wider view.','Overseas remote opportunities, kept separate from your primary search.'],jobs:['Discover','Explore what’s next.','SaaS and technology opportunities, checked against your experience.'],saved:['Saved','Keep the promising ones close.','Your shortlist stays on this device. Employer evidence still expires after 48 hours.'],profile:['Search profile','The experience behind the search.','Only mr.x. Only evidence supported by the supplied CV.'],sources:['Sources','Know what was checked.','Real employer feeds, actual check times and visible source failures.']};
  const [name, heading, intro] = labels[view];
  $('#page-name').textContent = name;
  $('#heading').textContent = heading;
  $('#intro').textContent = intro;
  $('#location').closest('label').hidden = view === 'international';
  $('#filters').hidden = !['jobs','international','saved'].includes(view);
  document.querySelectorAll('.nav').forEach(button => {
    button.classList.toggle('active', button.dataset.view === view);
    if (button.dataset.view === view) button.setAttribute('aria-current','page');
    else button.removeAttribute('aria-current');
  });
  $('#freshness').textContent = `Research checked ${date(research.checkedAt)} IST`;
  updateCounts();
  if (view === 'profile') renderProfile();
  else if (view === 'sources') renderSources();
  else renderJobs();
}

async function load() {
  $('#reload').disabled = true;
  for (const control of document.querySelectorAll('.nav, #filters input, #filters select')) control.disabled=!research;
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), 20000);
  try {
    const response = await fetch(`data/jobs.json?refresh=${Date.now()}`, {signal:controller.signal,cache:'no-store'});
    if (!response.ok) throw new Error('Employer research could not be loaded');
    const incoming = await response.json();
    try {
      const context = await fetch(`data/companies.json?refresh=${Date.now()}`, {signal:controller.signal,cache:'no-store'});
      if (!context.ok) throw new Error('Company research unavailable');
      const incomingContext = await context.json();
      if (incomingContext.schemaVersion !== 1 || !incomingContext.companies) throw new Error('Unexpected company research');
      companyResearch = incomingContext;
    } catch {companyResearch = null;}
    if (incoming.candidate !== 'mr.x' || !Array.isArray(incoming.jobs)) throw new Error('Unexpected research dataset');
    try {
      const index = await (await fetch('logos/index.json', {signal:controller.signal})).json();
      if (index && typeof index === 'object' && !Array.isArray(index)) logos = index;
    } catch {logos = {};}
    if (research && research.checkedAt !== incoming.checkedAt) {readerGeneration++;readerStates.clear();clearReaderCache();}
    research = incoming;
    newRoles = new Set([...newRoles, ...newSinceLastVisit(storage, incoming.jobs.filter(job => isFresh(job)).map(job => job.id))]);
    $('#status').innerHTML = '';
    render();
  } catch {
    $('#status').innerHTML = '<p class="notice error">The published research could not be loaded. Check your connection and choose Refresh listings to retry.</p>';
    if (!research) {$('#content').innerHTML = '';$('#freshness').textContent='Research unavailable';}
  } finally {
    clearTimeout(timeout);
    $('#reload').disabled = false;
    for (const control of document.querySelectorAll('.nav, #filters input, #filters select')) control.disabled=!research;
  }
}

function jobTitle(id) {
  const job = research.jobs.find(item => item.id === id);
  return job ? job.title : 'role';
}

// Re-render the list, keeping the viewport anchored and focus on the same or the next role.
function renderInPlace(id, focusNext = false, control = '.role-open') {
  const cards = [...document.querySelectorAll('.job')];
  const card = document.getElementById(`role-${id}`);
  const index = cards.indexOf(card);
  const top = card ? card.getBoundingClientRect().top : 0;
  const candidates = focusNext ? [...cards.slice(index + 1), ...cards.slice(0, Math.max(index, 0)).reverse()].map(item => item.id) : [`role-${id}`];
  renderJobs();
  const target = candidates.map(item => document.getElementById(item)).find(Boolean);
  if (target) {
    if (index >= 0) window.scrollBy({top: target.getBoundingClientRect().top - top, behavior:'instant'});
    (target.querySelector(focusNext ? '.role-open' : control) || target.querySelector('.role-open')).focus({preventScroll:true});
    target.scrollIntoView({block:'nearest', behavior:'instant'});
  } else {
    const panel = document.querySelector('.caught-up h2, .empty h2');
    if (panel) {panel.tabIndex = -1; panel.focus({preventScroll:true}); panel.scrollIntoView({block:'center', behavior: motion() ? 'smooth' : 'instant'});}
  }
}

function pass(id) {
  const before = {saved:{...saved},passed:{...passed}};
  if (!persist(decide(saved, passed, id, 'pass'))) return;
  lastDecision = {id, before};
  const card = document.getElementById(`role-${id}`);
  const finish = () => {renderInPlace(id, true); toast(`Passed on ${jobTitle(id)}.`, true);};
  if (card && motion() && !showPassed) {card.classList.add('leaving'); setTimeout(finish, 170);} else finish();
}

function restore(id) {
  const before = {saved:{...saved},passed:{...passed}};
  if (!persist(decide(saved, passed, id, 'clear'))) return;
  lastDecision = {id, before};
  renderInPlace(id, false, '[data-pass]');
  toast(`${jobTitle(id)} is back in the list.`, true);
}

function undo() {
  if (!lastDecision) return;
  const {id, before} = lastDecision;
  lastDecision = null;
  if (!persist(before)) return;
  $('#toast').classList.remove('visible');
  renderJobs();
  const card = document.getElementById(`role-${id}`);
  if (card) {card.scrollIntoView({block:'center', behavior:'instant'}); card.querySelector('.role-open').focus({preventScroll:true});}
  toast('Decision undone.');
}

function toggleShortcuts(force) {
  const panel = $('#shortcuts');
  const open = force ?? panel.hidden;
  panel.hidden = !open;
  $('#shortcuts-toggle').setAttribute('aria-expanded', String(open));
  if (open) panel.scrollIntoView({block:'nearest', behavior:'instant'});
}

document.addEventListener('keydown', event => {
  if (event.defaultPrevented || event.metaKey || event.ctrlKey || event.altKey) return;
  if (event.target.closest('input, select, textarea, [contenteditable]')) return;
  if (event.key === '?' || (event.shiftKey && (event.key === '/' || event.code === 'Slash'))) {event.preventDefault(); toggleShortcuts(); return;}
  if (event.key === 'Escape' && !$('#shortcuts').hidden) {toggleShortcuts(false); $('#shortcuts-toggle').focus(); return;}
  if (!research || !['jobs','international','saved'].includes(view)) return;
  const key = event.key.toLowerCase();
  if (key === 'u') {event.preventDefault(); undo(); return;}
  const openers = [...document.querySelectorAll('.job .role-open')];
  if (!openers.length) return;
  const current = event.target.closest?.('.job');
  const index = current ? openers.indexOf(current.querySelector('.role-open')) : -1;
  if (key === 'j' || key === 'k') {
    event.preventDefault();
    const next = openers[Math.min(openers.length - 1, Math.max(0, index < 0 ? 0 : index + (key === 'j' ? 1 : -1)))];
    next.focus({preventScroll:true});
    next.closest('.job').scrollIntoView({block:'nearest', behavior: motion() ? 'smooth' : 'instant'});
    return;
  }
  // Decisions act only on the role that has focus, never on an off-screen default.
  if (!current || !['s','x','o'].includes(key)) return;
  const card = current;
  if (key === 's') {event.preventDefault(); card.querySelector('[data-save]')?.click();}
  if (key === 'x') {event.preventDefault(); card.querySelector('[data-pass], [data-restore]')?.click();}
  if (key === 'o') {event.preventDefault(); card.querySelector('[data-details]')?.click();}
});

document.addEventListener('error', event => {
  const image = event.target;
  if (image.classList?.contains('logo-img')) {
    const tile = image.parentElement;
    tile.classList.add('monogram'); tile.setAttribute('aria-hidden','true'); tile.textContent = image.dataset.monogram;
  }
}, true);

document.addEventListener('toggle',event => {
  const id=event.target.dataset.companyContext;
  if (id) {if (event.target.open) companyExpanded.add(id); else companyExpanded.delete(id);}
},true);

document.addEventListener('click', event => {
  const button = event.target.closest('button');
  if (!button) return;
  if (button.dataset.view) switchView(button.dataset.view);
  if (button.hasAttribute('data-reset')) {if(view==='saved')view='jobs';$('#search').value='';$('#minimum').value='0';$('#location').value='all';$('#sort').value='match';showPassed=false;render();}
  if (button.hasAttribute('data-undo')) undo();
  if (button.hasAttribute('data-show-passed')) {showPassed = !showPassed; renderJobs(); $('[data-show-passed]')?.focus({preventScroll:true});}
  if (button.dataset.pass) pass(button.dataset.pass);
  if (button.dataset.restore) restore(button.dataset.restore);
  if (button.dataset.save) {
    const id = button.dataset.save;
    const before = {saved:{...saved},passed:{...passed}};
    const decision = decide(saved, passed, id, saved[id] ? 'clear' : 'save');
    const next = decision.saved;
    if (persist(decision)) {
      lastDecision = {id, before};
      if (view === 'saved' && !next[id]) {
        const card=document.getElementById(`role-${id}`);const top=card.getBoundingClientRect().top;
        const cards=[...document.querySelectorAll('.job')];const index=cards.indexOf(card);
        const following=cards[index+1]?.id || cards[index-1]?.id;
        renderJobs();const target=following && document.getElementById(following);
        if (target) {window.scrollBy({top:target.getBoundingClientRect().top-top,behavior:'instant'});target.querySelector('.role-open').focus({preventScroll:true});}
        else {window.scrollTo({top:0,behavior:'instant'});$('#heading').focus({preventScroll:true});}
      } else if (view !== 'saved') {renderInPlace(id, false, '[data-save]');} else {button.textContent=next[id] ? 'Saved' : 'Save role';button.setAttribute('aria-pressed',String(Boolean(next[id])));button.setAttribute('aria-label',`${next[id] ? 'Unsave' : 'Save'} ${research.jobs.find(job=>job.id===id).title} at ${research.jobs.find(job=>job.id===id).company}`);}
      toast(next[id] ? 'Saved on this device.' : 'Removed from saved.', true);}
  }
  if (button.dataset.readerRetry) {
    const job=research.jobs.find(job => job.id === button.dataset.readerRetry);
    if (job) {
      clearReaderCache();readerStates.delete(job.id);
      const target=document.getElementById(`reader-${job.id}`);
      target.innerHTML=readerContent(job);target.tabIndex=-1;target.focus({preventScroll:true});
      ensureReader(job,true);
    }
  }
  if (button.dataset.details) toggleRole(button.dataset.details);
  if (button.dataset.closeRole) toggleRole(button.dataset.closeRole,true);
  if (button.hasAttribute('data-close-research')) {
    const disclosure=button.closest('.company-research');disclosure.open=false;
    disclosure.scrollIntoView({block:'start',behavior:'instant'});disclosure.querySelector('summary').focus({preventScroll:true});
  }
});
$('.brand').addEventListener('click',event=>{if(research){event.preventDefault();switchView('jobs');}});
$('#reload').addEventListener('click',load);
$('#shortcuts-toggle').addEventListener('click',() => toggleShortcuts());
$('#search').addEventListener('input',renderJobs);
$('#location').addEventListener('change',renderJobs);
$('#minimum').addEventListener('change',renderJobs);
$('#sort').addEventListener('change',renderJobs);
$('.brand').addEventListener('click',event => {event.preventDefault();switchView('jobs');});
load();
