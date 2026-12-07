import {isFresh, visibleJobs, loadSaved, reliability} from './model.js';

const $ = selector => document.querySelector(selector);
const escape = text => String(text ?? '').replace(/[&<>"']/g, character => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[character]));
const date = stamp => new Date(stamp).toLocaleString('en-IN', {timeZone:'Asia/Kolkata',day:'numeric',month:'short',hour:'numeric',minute:'2-digit'});
let research;
let view = 'jobs';
let storage;
try {storage = window.localStorage;} catch {storage = null;}
let saved = storage ? loadSaved(storage) : {};
const expanded = new Set();
let toastTimer;

function toast(message) {
  $('#toast').textContent = message;
  $('#toast').classList.add('visible');
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => $('#toast').classList.remove('visible'), 2600);
}

function updateCounts() {
  const fresh = research.jobs.filter(job => isFresh(job));
  $('#nav-count').textContent = fresh.length;
  $('#saved-count').textContent = fresh.filter(job => saved[job.id]).length || '';
}

function jobRow(job) {
  const isExpanded = expanded.has(job.id);
  const isSaved = Boolean(saved[job.id]);
  return `<article class="job">
    <div><p class="company">${escape(job.company)}</p><h2>${escape(job.title)}</h2><div class="job-meta"><span>${escape(job.location)}</span><span>Pay not verified</span></div><div class="tags">${job.fit.supported.slice(0,4).map(skill => `<span class="tag">${escape(skill)}</span>`).join('')}</div>${job.fit.gaps.length ? `<p class="gap-note">${job.fit.gaps.length} point${job.fit.gaps.length === 1 ? '' : 's'} to confirm</p>` : ''}</div>
    <div class="fit"><strong>${escape(job.fit.total)}%</strong><span>evidence match</span><button class="save" data-save="${escape(job.id)}" aria-pressed="${isSaved}" aria-label="${isSaved ? 'Unsave' : 'Save'} ${escape(job.title)} at ${escape(job.company)}">${isSaved ? 'Saved' : 'Save role'}</button></div>
    <div class="row-actions"><button class="details-toggle" data-details="${escape(job.id)}" aria-expanded="${isExpanded}" aria-controls="detail-${escape(job.id)}">${isExpanded ? 'Hide match details' : 'Review match details'}</button><a class="employer-link" href="${escape(job.url)}" target="_blank" rel="noopener noreferrer">View employer listing <span aria-hidden="true">↗</span></a></div>
    ${isExpanded ? `<section class="details" id="detail-${escape(job.id)}"><h3>Why this role surfaced</h3><p>${escape(job.fit.supported.join(', '))} overlap with CV-supported experience. This is an automated comparison of the full employer description; requirements and role scope still need review.</p><table class="breakdown"><thead><tr><th scope="col">Match component</th><th scope="col">Points</th><th scope="col">Evidence</th></tr></thead><tbody>${job.fit.categories.map(category => `<tr><th scope="row">${escape(category.name)}</th><td>${escape(category.points)}/${escape(category.weight)}</td><td>${escape(category.evidence)}</td></tr>`).join('')}</tbody></table><h3>Confirm before pursuing</h3><ul>${(job.fit.gaps.length ? job.fit.gaps : ['No additional named gaps were detected by these rules; independently review the full requirements.']).map(gap => `<li>${escape(gap)}</li>`).join('')}<li>Annual total compensation, working hours and team culture are not verified.</li></ul><h3>From the employer description</h3><p>${escape(job.excerpt)}… <a href="${escape(job.url)}" target="_blank" rel="noopener noreferrer">Read the full description</a>.</p><p class="evidence-date">Exact application evidence checked ${escape(date(job.lastConfirmedOpenAt))} IST. ${escape(job.refreshState)}. Confirmations expire after 48 hours.</p></section>` : ''}
  </article>`;
}

function renderJobs() {
  const filters = {query:$('#search').value, location:$('#location').value, minimum:Number($('#minimum').value), savedOnly:view === 'saved'};
  const jobs = visibleJobs(research.jobs, filters, saved);
  const fresh = research.jobs.filter(job => isFresh(job)).length;
  $('#content').innerHTML = `<div class="summary"><span><strong>${jobs.length} ${view === 'saved' ? 'saved' : 'matching'} role${jobs.length === 1 ? '' : 's'}</strong> · ${fresh} employer-confirmed</span><span>Best evidence match first</span></div>` + (jobs.length ? `<div class="list">${jobs.map(jobRow).join('')}</div>` : `<div class="empty"><h2>${view === 'saved' ? 'Your shortlist starts here.' : 'No roles match these filters.'}</h2><p>${view === 'saved' ? 'Save a role from Discover to return to its evidence and employer listing.' : 'Try a broader title or remove the match filter. Only roles confirmed within the last 48 hours appear here.'}</p><button class="quiet-button" data-reset>${view === 'saved' ? 'Browse current roles' : 'Clear filters'}</button></div>`);
}

function renderProfile() {
  const profile = research.profile;
  $('#content').innerHTML = `<section class="document"><h2>A search shaped around mr.x.</h2><dl class="fact-list"><dt>Primary focus</dt><dd>Manager level and above: digital marketing, demand generation, growth, Head of Marketing and marketing director roles</dd><dt>Employer preference</dt><dd>${escape(profile.employerPreference)}</dd><dt>Locations</dt><dd>${escape(profile.locations.join(' · '))}${profile.locationPreferenceConfirmed ? '' : ' (provisional)'}</dd><dt>Pay target</dt><dd>${profile.minimumTotalCtcLpa === null ? 'Open. No salary threshold has been assumed.' : `₹${escape(profile.minimumTotalCtcLpa)}L annual total CTC`}</dd><dt>Documented experience</dt><dd>${escape(profile.experienceYears)} years through June 2026. Manager-level responsibility confirmed. Later experience needs confirmation.</dd></dl><h3>CV-supported capabilities</h3><p>${escape(Object.keys(profile.responsibilities).join(' · '))}</p><h3>Named tools</h3><p>${escape(Object.values(profile.tools).flat().join(' · '))}</p><h3>How matching works</h3><p>Responsibilities carry 35 points, tools and analysis 20, experience and scope 20, industry 15, and location 10. Scores use full employer descriptions and the supplied CV evidence. Missing tools remain gaps; unknown salary never causes rejection. These are evidence heuristics, not interview probabilities or independent Career Ops ratings.</p><h3>What stays out</h3><p>The source CV, real name, contact details, education history and identifying employment history are excluded from this app and its public build. No application, message or resume upload happens here. Saved roles stay in this browser.</p></section>`;
}

function renderSources() {
  const observed = reliability(research.observations);
  const failures = research.sources.filter(source => !['Complete','Search complete'].includes(source.status)).length;
  $('#content').innerHTML = `<p class="notice">${observed.days}/${observed.required} real IST days observed. ${failures} incomplete source${failures === 1 ? '' : 's'} in the latest scan. An unavailable source never establishes that a role is closed. Paid search calls: ${research.paidSearchCalls}.</p><div class="table-wrap"><table class="sources-table"><thead><tr><th scope="col">Employer</th><th scope="col">Latest check</th><th scope="col">Postings read</th><th scope="col">Eligible roles</th></tr></thead><tbody>${research.sources.map(source => `<tr><th scope="row">${escape(source.company)}</th><td class="${['Complete','Search complete'].includes(source.status) ? '' : 'source-problem'}">${escape(source.status)}</td><td>${source.examined}</td><td>${source.relevant}</td></tr>`).join('')}</tbody></table></div><p class="notice">Research checked ${escape(date(research.checkedAt))} IST. Seven calendar days cannot be certified on day one. Discovery status does not prove that a hosting deployment succeeded.</p>`;
}

function render() {
  if (!research) return;
  const labels = {jobs:['Discover','Explore what’s next.','SaaS and technology opportunities, checked against your experience.'],saved:['Saved','Keep the promising ones close.','Your shortlist stays on this device. Employer evidence still expires after 48 hours.'],profile:['Search profile','The experience behind the search.','Only mr.x. Only evidence supported by the supplied CV.'],sources:['Sources','Know what was checked.','Real employer feeds, actual check times and visible source failures.']};
  const [name, heading, intro] = labels[view];
  $('#page-name').textContent = name;
  $('#heading').textContent = heading;
  $('#intro').textContent = intro;
  $('#filters').hidden = !['jobs','saved'].includes(view);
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
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), 20000);
  try {
    const response = await fetch(`data/jobs.json?refresh=${Date.now()}`, {signal:controller.signal,cache:'no-store'});
    if (!response.ok) throw new Error('Employer research could not be loaded');
    const incoming = await response.json();
    if (incoming.candidate !== 'mr.x' || !Array.isArray(incoming.jobs)) throw new Error('Unexpected research dataset');
    research = incoming;
    $('#status').innerHTML = '';
    render();
  } catch {
    $('#status').innerHTML = '<p class="notice error">The published research could not be loaded. Check your connection and choose Refresh listings to retry.</p>';
    if (!research) $('#content').innerHTML = '';
  } finally {
    clearTimeout(timeout);
    $('#reload').disabled = false;
  }
}

document.addEventListener('click', event => {
  const button = event.target.closest('button');
  if (!button) return;
  if (button.dataset.view) {view = button.dataset.view; render();}
  if (button.hasAttribute('data-reset')) {view='jobs';$('#search').value='';$('#minimum').value='0';$('#location').value='all';render();}
  if (button.dataset.save) {
    const id = button.dataset.save;
    const next = {...saved};
    if (next[id]) delete next[id]; else next[id] = true;
    try {if (!storage) throw new Error('Storage unavailable');storage.setItem('mr.x.saved',JSON.stringify(next)); saved=next; render();document.querySelector(`[data-save="${CSS.escape(id)}"]`)?.focus();toast(next[id] ? 'Role saved on this device.' : 'Role removed from saved.');}
    catch {toast('This browser could not save the role. Check storage permissions.');}
  }
  if (button.dataset.details) {
    const id=button.dataset.details;
    if (expanded.has(id)) expanded.delete(id); else expanded.add(id);
    renderJobs();
    document.querySelector(`[data-details="${CSS.escape(id)}"]`)?.focus();
  }
});
$('#reload').addEventListener('click',load);
$('#search').addEventListener('input',renderJobs);
$('#location').addEventListener('change',renderJobs);
$('#minimum').addEventListener('change',renderJobs);
$('.brand').addEventListener('click',event => {event.preventDefault();view='jobs';render();});
load();
