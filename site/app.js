import {isFresh, visibleJobs, loadSaved, reliability, availabilityNotice, postedLabel, postedTime, newSinceLastVisit, loadPassed, triageProgress, decide} from './model.js';
import {loadListing, safeDescription, clearReaderCache, ListingUnavailableError} from './reader.js';
import {SECTORS, FIELD, radiusFor, layout, wedges} from './map.js';
import {riseWords, countUp, sweepField, revealRows, foldAway, flyTo, bump, carry, fillBars, burst, placeMarker, changeView, dragCard} from './motion.js';

const $ = selector => document.querySelector(selector);
const escape = text => String(text ?? '').replace(/[&<>"']/g, character => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[character]));
const date = stamp => new Date(stamp).toLocaleString('en-IN', {timeZone:'Asia/Kolkata',day:'numeric',month:'short',hour:'numeric',minute:'2-digit'});
const motion = () => window.matchMedia('(prefers-reduced-motion: no-preference)').matches;
const plural = (count, word) => `${count} ${word}${count === 1 ? '' : 's'}`;
const LIST_VIEWS = ['jobs','international','saved'];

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
let newRoles = new Set();
let fileId = null;
let deckLane = 'primary';
const caughtUp = new Set();
const renderedViews = new Set();
const mapShown = new Set();
const companyExpanded = new Set();
const readerStates = new Map();
const viewFilters = new Map();
let toastTimer;
let readerGeneration = 0;
// True when a view has just been entered: the headline, counts and list play their arrival once.
let entrance = true;

const deck = $('#deck');
const file = $('#file');
const jobById = id => research?.jobs.find(job => job.id === id);
const laneOf = current => current === 'international' ? 'international' : current === 'saved' ? null : 'primary';
const placeName = lane => lane === 'international' ? 'Global remote' : 'Discover';

function toast(message, undo = false) {
  const host = file.open ? file : deck.open ? deck : document.body;
  const element = $('#toast');
  if (element.parentElement !== host) host.append(element);
  element.innerHTML = `<span>${escape(message)}</span>${undo ? '<button class="toast-action" data-undo>Undo <kbd>U</kbd></button>' : ''}`;
  element.classList.add('visible');
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => element.classList.remove('visible'), undo ? 6500 : 2600);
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

// One place for every decision, so undo always restores the exact previous state.
function commit(id, decision) {
  const before = {saved:{...saved},passed:{...passed}};
  if (!persist(decide(saved, passed, id, decision))) return false;
  lastDecision = {id, before};
  return true;
}

function monogram(company) {
  const words = company.replace(/[^\p{L}\p{N} ]/gu, ' ').trim().split(/\s+/);
  return ((words[0]?.[0] || '') + (words[1]?.[0] || '')).toUpperCase() || '·';
}

function logoFile(company) {
  const name = logos[company];
  return name && /^[a-z0-9-]+\.png$/.test(name) ? name : null;
}

function logo(company, small = false) {
  const name = logoFile(company);
  const size = small ? 28 : 48;
  return name
    ? `<span class="logo${small ? ' small' : ''}"><img class="logo-img" src="logos/${escape(name)}" alt="" width="${size}" height="${size}" loading="lazy" decoding="async" data-monogram="${escape(monogram(company))}"></span>`
    : `<span class="logo monogram${small ? ' small' : ''}" aria-hidden="true">${escape(monogram(company))}</span>`;
}

function updateCounts() {
  const fresh = research.jobs.filter(job => isFresh(job));
  $('#nav-count').textContent = fresh.filter(job => (job.lane || 'primary') === 'primary').length;
  $('#international-count').textContent = fresh.filter(job => job.lane === 'international').length;
  $('#saved-count').textContent = fresh.filter(job => saved[job.id]).length || '';
}

// Six segments, one per match component, each as wide as its weight and filled by its points.
function strip(job) {
  let x = 0;
  const segments = job.fit.categories.map(category => {
    const width = Math.max(0, category.weight - 1.4);
    const segment = `<rect class="track" x="${x}" width="${width}" height="6" rx="1"/><rect class="fill" x="${x}" width="${(width * category.points / category.weight).toFixed(2)}" height="6" rx="1"/>`;
    x += category.weight;
    return segment;
  }).join('');
  return `<svg class="strip" viewBox="0 0 ${Math.max(1, x - 1.4)} 6" preserveAspectRatio="none" aria-hidden="true">${segments}</svg>`;
}

function decisionButtons(job, allowPass = true) {
  const isSaved = Boolean(saved[job.id]);
  const isPassed = !isSaved && Boolean(passed[job.id]);
  const name = `${escape(job.title)} at ${escape(job.company)}`;
  const passButton = !allowPass ? '' : isPassed
    ? `<button class="pass" data-restore="${escape(job.id)}" aria-label="Restore ${name}">Restore</button>`
    : `<button class="pass" data-pass="${escape(job.id)}" aria-label="Pass on ${name}">Pass</button>`;
  return `<span class="decision">${passButton}<button class="save" data-save="${escape(job.id)}" aria-pressed="${isSaved}" aria-label="${isSaved ? 'Unsave' : 'Save'} ${name}">${isSaved ? 'Saved' : 'Save'}</button></span>`;
}

// Short forms for the list; the role file keeps the employer's full wording.
function shortPlace(location) {
  const places = String(location || '').split(';').map(part => part.replace(/\(.*?\)/g, '').split(',')[0].trim()).filter(Boolean);
  const remote = /remote/i.test(location) && !/remote/i.test(places[0] || '');
  return `${places[0] || 'Location not stated'}${places.length > 1 ? ` +${places.length - 1}` : ''}${remote ? ' · Remote' : ''}`;
}

function shortAge(job) {
  const time = postedTime(job);
  if (time === null) return '';
  const days = Math.max(0, Math.floor((Date.now() - time) / 86400000));
  return days === 0 ? 'Today' : days < 60 ? `${days}d ago` : `${Math.round(days / 30)}mo ago`;
}

const ICON = {
  place:'<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 21s7-6.2 7-11.5a7 7 0 0 0-14 0C5 14.800 12 21 12 21z"/><circle cx="12" cy="9.5" r="2.5"/></svg>',
  age:'<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/></svg>',
  years:'<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="3" y="7" width="18" height="13" rx="2"/><path d="M9 7V5a2 2 0 0 1 2-2h2a2 2 0 0 1 2 2v2M3 13h18"/></svg>',
  pay:'<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="3" y="6" width="18" height="12" rx="2"/><circle cx="12" cy="12" r="2.5"/></svg>',
  yes:'<svg viewBox="0 0 24 24" aria-hidden="true"><path d="m5 12.5 4.5 4.5L19 7.5"/></svg>',
  check:'<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 4 3 20h18zM12 10v5M12 17.5v.5"/></svg>',
};
const TOOL_NAMES = {hubspot:'HubSpot', ga4:'GA4', 'google analytics 4':'GA4', 'google tag manager':'GTM', sql:'SQL', capi:'CAPI', 'conversions api':'Conversions API', 'genai saas':'GenAI SaaS', 'consumer saas':'Consumer SaaS'};
const SHORT_MATCH = {'Paid acquisition':'paid', 'Organic acquisition':'organic', 'Demand and lifecycle':'demand', 'Commercial strategy':'strategy', 'Measurement':'measurement', 'Leadership':'leadership'};

// What the employer asks for in years, read from the match evidence: "4–7 yrs", "8+ yrs".
function yearsAsked(job) {
  const evidence = job.fit.categories.find(category => category.name === 'Experience and scope')?.evidence || '';
  const asked = /employer asks for: (\d+)(?: to (\d+)|\+)? years/.exec(evidence);
  return asked ? `${asked[1]}${asked[2] ? `–${asked[2]}` : '+'} yrs` : '';
}

// A caution in a few words; the role file carries the full sentence.
function shortCheck(gap) {
  const tools = /^Asks for (.+?); not established/.exec(gap);
  if (tools) return `${tools[1].split(', ').slice(0, 2).map(tool => TOOL_NAMES[tool] || tool.replace(/\b[a-z]/, letter => letter.toUpperCase())).join(', ')}${tools[1].split(', ').length > 2 ? '…' : ''} not on CV`;
  const years = /^Advertised (\d+)\+ years/.exec(gap);
  if (years) return `Asks ${years[1]}+ years`;
  const old = /^Posted (\d+) months ago/.exec(gap);
  if (old) return `Open ${old[1]} months`;
  if (/tops out at|below the confirmed/.test(gap)) return 'May be below your level';
  if (/People-management/.test(gap)) return 'Team scope not stated';
  if (/Worldwide\/APAC/.test(gap)) return 'Confirm India terms';
  if (/contractor/i.test(gap)) return 'Contractor terms';
  const market = /^Asks for (.+?-market) experience/.exec(gap);
  if (market) return `${market[1]} experience`;
  return gap.split(/[;,.]/)[0].split(' ').slice(0, 5).join(' ');
}

function row(job) {
  const isSaved = Boolean(saved[job.id]);
  const isPassed = !isSaved && Boolean(passed[job.id]);
  const notice = availabilityNotice(job, readerStates.get(job.id)?.unavailable);
  const tag = isPassed ? '<span class="tag">Passed</span>' : newRoles.has(job.id) ? '<span class="tag new-tag">New</span>' : '';
  const scope = view === 'saved' && job.lane === 'international' ? ' · Global remote' : '';
  const pay = job.compensation?.pay?.length ? job.compensation.pay.join(' · ') : '';
  const fact = (icon, text, label) => text ? `<li>${ICON[icon]}<span class="sr-only">${label}: </span>${escape(text)}</li>` : '';
  const facts = fact('place', shortPlace(job.location) + scope, 'Location') + fact('age', shortAge(job), 'Posted') + fact('years', yearsAsked(job), 'Experience asked') + fact('pay', pay, 'Pay');
  const matches = job.fit.supported;
  const shown = matches.slice(0, 3).map(item => SHORT_MATCH[item] || item).join(', ');
  const gaps = job.fit.gaps;
  // Two short signals at most: what lines up and the first thing to check. The role file has the rest.
  const signals = `${shown ? `<span class="fit-yes">${ICON.yes}Matches ${escape(shown)}${matches.length > 3 ? ` +${matches.length - 3}` : ''}</span>` : ''}${gaps[0] ? `<span class="fit-check" title="${escape(gaps.join(' · '))}">${ICON.check}${escape(shortCheck(gaps[0]))}${gaps.length > 1 ? ` +${gaps.length - 1}` : ''}</span>` : ''}`;
  return `<article class="row${isPassed ? ' is-passed' : ''}" id="role-${escape(job.id)}" data-job-id="${escape(job.id)}">${logo(job.company)}<div class="row-main"><p class="availability-note" role="status"${notice ? '' : ' hidden'}>${escape(notice)}</p><h3><button class="role-open" data-open="${escape(job.id)}" aria-haspopup="dialog" aria-label="Open ${escape(job.title)} at ${escape(job.company)}">${escape(job.title)}</button>${tag}</h3><p class="row-company">${escape(job.company)}</p><ul class="row-facts">${facts}</ul>${signals ? `<p class="row-signals">${signals}</p>` : ''}</div><div class="row-fit"><span class="score" aria-label="${escape(job.fit.total)} percent evidence match">${escape(job.fit.total)}<small>%</small></span><span class="score-label">match</span></div>${decisionButtons(job, view !== 'saved')}</article>`;
}

/* The field */
function renderMap(pool, lane) {
  const svg = $('#map');
  const centre = FIELD.size / 2;
  const polar = (radius, degrees) => [centre + radius * Math.cos(degrees * Math.PI / 180), centre + radius * Math.sin(degrees * Math.PI / 180)];
  const rings = [90,70,50].map(fit => `<circle class="ring${fit === 90 ? ' best' : ''}" cx="${centre}" cy="${centre}" r="${radiusFor(fit)}"/><text class="ring-label" x="${centre + radiusFor(fit) - 4}" y="${centre - 5}" text-anchor="end">${fit}%</text>`).join('');
  const points = pool.map(job => ({id:job.id, title:job.title, fit:job.fit.total}));
  const spans = wedges(points);
  const spokes = spans.map(({from}) => {
    const [x1,y1] = polar(FIELD.inner - 26, from), [x2,y2] = polar(FIELD.outer + 8, from);
    return `<line class="spoke" x1="${x1.toFixed(1)}" y1="${y1.toFixed(1)}" x2="${x2.toFixed(1)}" y2="${y2.toFixed(1)}"/>`;
  }).join('');
  const labels = SECTORS.map((sector, index) => {
    const [x,y] = polar(FIELD.outer + 30, (spans[index].from + spans[index].to) / 2);
    return `<text class="sector-label" x="${x.toFixed(1)}" y="${(y + 4).toFixed(1)}" text-anchor="middle">${escape(sector.label)}</text>`;
  }).join('');
  // Marks shrink as the field fills so they keep their own space.
  const field = {...FIELD, node:pool.length > 44 ? 12 : pool.length > 30 ? 14 : FIELD.node};
  const places = layout(points, field);
  const radius = field.node;
  const nodes = places.map(place => {
    const job = pool.find(item => item.id === place.id);
    const name = logoFile(job.company);
    const state = saved[job.id] ? ' is-saved' : passed[job.id] ? ' is-passed' : '';
    const mark = name
      ? `<image href="logos/${escape(name)}" x="${-radius + 2}" y="${-radius + 2}" width="${radius * 2 - 4}" height="${radius * 2 - 4}" clip-path="url(#node-clip)" preserveAspectRatio="xMidYMid meet"/>`
      : `<text>${escape(monogram(job.company))}</text>`;
    return `<g class="node${name ? '' : ' monogram'}${state}${newRoles.has(job.id) ? ' is-new' : ''}" data-node="${escape(job.id)}" data-x="${place.x}" data-y="${place.y}"><g class="node-body"><circle class="node-bg" r="${radius}"/>${mark}<circle class="node-ring" r="${radius}"/><circle class="node-flag" cx="${radius - 3}" cy="${-radius + 3}" r="4.5"/></g></g>`;
  }).join('');
  svg.innerHTML = `<defs><clipPath id="node-clip" clipPathUnits="objectBoundingBox"><circle cx=".5" cy=".5" r=".5"/></clipPath></defs><circle class="zone" cx="${centre}" cy="${centre}" r="${FIELD.outer + 8}"/><circle class="zone mid" cx="${centre}" cy="${centre}" r="${radiusFor(70)}"/>${rings}${spokes}${labels}<circle class="you" cx="${centre}" cy="${centre}" r="30"/><circle class="you-halo" cx="${centre}" cy="${centre}" r="36"/><text class="you-label" x="${centre}" y="${centre}" text-anchor="middle" dominant-baseline="central">mr.x</text>${nodes}`;
  // Positions are set through the CSSOM (allowed by the style-src policy) so the first arrival can animate.
  const first = !mapShown.has(lane) && motion();
  mapShown.add(lane);
  const elements = [...svg.querySelectorAll('.node')];
  elements.forEach(node => {node.style.transform = `translate(${node.dataset.x}px,${node.dataset.y}px)`;});
  // Marks sit in their places from the start; the first arrival is a sweep that raises each one as it passes.
  if (first) sweepField(svg, centre, FIELD.outer + 8, FIELD.start);
  $('#map-tip').hidden = true;
}

function renderHero(progress, lane, undecided) {
  const hero = $('#hero');
  const titles = {jobs:'Your next move, <em>in view</em>', international:'The wider <em>field</em>', saved:'The ones worth <em>a closer look</em>', profile:'The experience behind <em>the search</em>', sources:'Know what <em>was checked</em>'};
  $('#heading').innerHTML = titles[view];
  hero.classList.toggle('solo', !['jobs','international'].includes(view));
  const feeds = research.sources.length;
  const intro = {
    jobs:`<strong><span class="count">${progress.total}</span> current role${progress.total === 1 ? '' : 's'}</strong> in Chennai, Bengaluru and remote India, from <strong><span class="count">${feeds}</span></strong> employer feeds, placed by how closely each matches your experience.`,
    international:`<strong>${plural(progress.total, 'worldwide or APAC remote role')}</strong> whose published scope includes India. Confirm India engagement, working hours and location pay before pursuing any of them.`,
    saved:'Your shortlist stays on this device. Employer evidence still expires after 48 hours.',
    profile:'Only mr.x. Only evidence supported by the supplied CV.',
    sources:'Real employer feeds, actual check times and visible source failures.',
  };
  $('#intro').innerHTML = intro[view];
  $('#freshness').textContent = `Employer evidence checked ${date(research.checkedAt)} IST`;
  $('#hero-triage').innerHTML = !lane || !progress.total ? '' : `<div class="triage"><div class="triage-count"><strong>${progress.reviewed} of ${progress.total} reviewed</strong><span>${progress.kept} saved · ${progress.skipped} passed</span></div><progress max="${progress.total}" value="${progress.reviewed}" aria-label="Roles reviewed in ${placeName(lane)}">${progress.reviewed} of ${progress.total}</progress><div class="hero-cta">${undecided ? `<button class="cta" data-review>${progress.reviewed ? `Continue review · ${undecided} left` : `Review ${plural(undecided, 'role')}`} <kbd>R</kbd></button>` : progress.kept ? `<button class="cta" data-view="saved">Open ${plural(progress.kept, 'saved role')}</button>` : ''}${progress.skipped ? `<button class="text-button" data-show-passed aria-pressed="${showPassed}">${showPassed ? 'Hide passed roles' : `Show ${progress.skipped} passed`}</button>` : ''}</div></div>`;
}

function currentFilters() {
  return {query:$('#search').value, location:view === 'international' ? 'all' : $('#location').value, minimum:Number($('#minimum').value), sort:$('#sort').value, passed, showPassed, savedOnly:view === 'saved', lane:laneOf(view)};
}

function donePanel(progress, lane, arriving) {
  return `<div class="caught-up${arriving ? ' arrive' : ''}"><svg class="done-mark" viewBox="0 0 48 48" aria-hidden="true"><circle cx="24" cy="24" r="22"/><path d="m15 25 6 6 12-13"/></svg><h2>That’s every role in ${placeName(lane)}.</h2><p>${progress.kept} saved for a closer look, ${progress.skipped} passed. Employers are checked every hour; anything new comes back here marked New.</p><div class="caught-up-actions">${progress.kept ? `<button class="quiet-button" data-view="saved">Open ${plural(progress.kept, 'saved role')}</button>` : ''}<button class="quiet-button" data-show-passed aria-pressed="false">Show passed roles</button></div></div>`;
}

function renderJobs() {
  const filters = currentFilters();
  const lane = filters.lane;
  const jobs = visibleJobs(research.jobs, filters, saved);
  const progress = triageProgress(research.jobs, lane, saved, passed);
  const filtered = Boolean(filters.query.trim()) || filters.location !== 'all' || filters.minimum > 0;
  const undecided = jobs.filter(job => !saved[job.id] && !passed[job.id]).length;
  // The completion moment plays only when the last decision is made in this session, never on load.
  const arriving = progress.done && renderedViews.has(view) && !caughtUp.has(view);
  renderedViews.add(view);
  if (progress.done) caughtUp.add(view); else caughtUp.delete(view);
  renderHero(progress, lane, undecided);
  if (lane) renderMap(visibleJobs(research.jobs, {...filters, showPassed:true}, saved), lane);
  const fresh = jobs.filter(job => newRoles.has(job.id)).length;
  const allDone = !jobs.length && progress.done && !filtered && view !== 'saved';
  const summary = `<div class="summary" role="status"><span><strong>${allDone ? `All ${plural(progress.total, 'role')} reviewed` : plural(jobs.length, view === 'saved' ? 'saved role' : 'role')}</strong>${fresh ? ` · ${fresh} new since your last visit` : ''}</span><span>Ordered by ${filters.sort === 'newest' ? 'newest posting' : 'best evidence match'}</span></div>`;
  const hidden = progress.skipped && !showPassed && view !== 'saved';
  const empty = `<div class="empty"><h2>${view === 'saved' ? 'Your shortlist starts here.' : 'No roles match these filters.'}</h2><p>${view === 'saved' ? 'Save a role from Discover and it waits here with its evidence and employer listing.' : hidden ? `${plural(progress.skipped, 'passed role')} ${progress.skipped === 1 ? 'is' : 'are'} hidden and may match. Try a broader title, remove a filter or show passed roles.` : 'Try a broader title or remove the match filter. Only roles confirmed within the last 48 hours appear here.'}</p><div class="caught-up-actions">${hidden ? '<button class="quiet-button" data-show-passed aria-pressed="false">Show passed roles</button>' : ''}<button class="quiet-button" data-reset>${view === 'saved' ? 'Browse current roles' : 'Clear filters'}</button></div></div>`;
  $('#content').innerHTML = summary + (allDone ? donePanel(progress, lane, arriving) : jobs.length ? `<div class="roles">${jobs.map(row).join('')}</div>` : empty);
  if (allDone && arriving) burst($('#content .done-mark'));
  arrive();
}

// Plays once per entry into a view; later re-renders (filters, decisions) stay still.
function arrive() {
  if (!entrance) return;
  entrance = false;
  riseWords($('#heading'));
  document.querySelectorAll('#intro .count').forEach(number => countUp(number));
  revealRows($('#content .roles'));
}

/* The role file */
function readerContent(job) {
  const state = readerStates.get(job.id);
  if (!state || state.status === 'loading') return '<p class="reader-status" role="status">Loading the complete employer listing…</p>';
  if (state.status === 'error') return `<p class="notice error">${state.unavailable ? 'This exact listing is missing from the current employer feed. Availability is unconfirmed; the vacancy is not marked closed.' : 'The employer listing could not be loaded here. Retry the request or check the employer page. A failed request does not establish closure.'} Your last verified match remains above.</p><button class="quiet-button" data-reader-retry="${escape(job.id)}">Retry employer listing</button>`;
  const details = state.content;
  return `<dl class="listing-facts">${details.facts.map(([label,value]) => `<div><dt>${escape(label)}</dt><dd>${escape(value)}</dd></div>`).join('')}</dl><p class="reader-provenance">${job.employerDescription ? 'Complete employer description captured during the scheduled scan.' : 'Loaded directly from the employer.'} Published pay, benefits, working hours and hiring steps appear below when the employer states them; missing terms remain unconfirmed.</p><div class="employer-description">${safeDescription(details.html,details.plain)}</div>${job.employerDescription ? `<p class="evidence-date">Employer text checked ${escape(date(job.lastConfirmedOpenAt))} IST. Updated by the hourly scan.</p>` : `<p class="evidence-date">Employer text loaded ${escape(date(state.loadedAt))} IST. This does not update the scan's confirmation time.</p><button class="quiet-button" data-reader-retry="${escape(job.id)}">Refresh employer text</button>`}`;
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
  const text = availabilityNotice(job,readerStates.get(job.id)?.unavailable);
  for (const notice of document.querySelectorAll(`#role-${CSS.escape(job.id)} .availability-note, .file [data-note="${CSS.escape(job.id)}"]`)) {notice.textContent = text; notice.hidden = !text;}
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
  const open = companyExpanded.has(job.company) ? ' open' : '';
  if (!company) return `<p>Company research ${companyResearch ? 'has not been prepared for this employer yet.' : 'could not be loaded. Choose Refresh to retry.'} Vacancy evidence remains available.</p>`;
  const age = Date.now() - new Date(companyResearch.reviewedAt).getTime();
  const stale = !Number.isFinite(age) || age < 0 || age >= 7 * 86400000;
  return `<details class="company-research" data-company-context="${escape(job.company)}"${open}><summary><span class="research-title">Revenue, funding, reviews and news</span><span class="research-summary">Reviewed ${escape(date(companyResearch.reviewedAt))} IST${stale ? ' · over 7 days old; recheck before relying on it' : ' · public-source snapshot'}</span></summary><div class="company-context"><p class="research-method">Company claims, financial estimates and anonymous reviews are labelled. Sources were checked separately from vacancy scans.</p><dl class="company-facts">${company.facts.map(fact => `<div><dt>${escape(fact.label)} <span>${escape(fact.status)}</span></dt><dd><p>${escape(fact.text)}</p>${fact.sources.length ? `<div class="research-sources">${sourceLinks(fact.sources)}</div>` : ''}</dd></div>`).join('')}</dl><h4>Recent news and dated context</h4>${company.news.length ? `<ul class="company-news">${company.news.map(item => `<li><time datetime="${escape(item.date)}">${escape(item.date)}</time><p>${escape(item.text)}</p>${sourceLinks([{label:item.source,url:item.url}])}</li>`).join('')}</ul>` : '<p>No independently matched material announcement from the 90-day news window was verified in this review. Older developments and review concerns appear above.</p>'}<details class="research-methodology"><summary>How this research was prepared</summary><p>${escape(companyResearch.methodology)}</p></details><h4>Questions for the recruiter</h4><p>Confirm the hiring entity, funded headcount, reporting line, team turnover and working hours. For equity, ask about the instrument, grant size, vesting, exercise cost and liquidity. A funding round does not establish an employee equity offer.</p></div></details>`;
}

function compensationContent(job) {
  const terms = job.compensation;
  return `<p>${terms?.pay?.length ? `Published pay: ${escape(terms.pay.join(' · '))}. Country, period, base versus total pay and applicability to this role must be confirmed.` : 'No numeric pay range was extracted from the employer listing. Total compensation is unconfirmed; unknown pay does not exclude this role.'}</p><p>${terms?.equity?.length ? terms.equity.map(item => `<strong>${escape(item.label)}</strong>: ${escape(item.evidence)}`).join('<br>') + '. Grant size, eligibility and terms need confirmation.' : 'No explicit ESOP, stock-option or RSU offer was identified in this vacancy. This means not stated, not that equity is unavailable.'}</p><p class="evidence-date">${terms?.checkedAt ? `Vacancy terms checked ${escape(date(terms.checkedAt))} IST. ` : ''}Tags describe published wording, not a verified offer.</p>`;
}

function fileActions(job) {
  return `<button class="quiet-button" data-close-file>Close <kbd>Esc</kbd></button>${decisionButtons(job, true)}`;
}

function fileContent(job) {
  const notice = availabilityNotice(job, readerStates.get(job.id)?.unavailable);
  const breakdown = job.fit.categories.map(category => `<div><dt>${escape(category.name)}</dt><span class="points">${escape(category.points)} of ${escape(category.weight)}</span><svg class="bar" viewBox="0 0 100 5" preserveAspectRatio="none" aria-hidden="true"><rect class="track" width="100" height="5" rx="1"/><rect class="fill" width="${(100 * category.points / category.weight).toFixed(1)}" height="5" rx="1"/></svg><dd>${escape(category.evidence)}</dd></div>`).join('');
  const gaps = job.fit.gaps.length ? job.fit.gaps : ['No additional named gaps were detected by these rules; independently review the full requirements.'];
  return `<header class="file-top"><a class="quiet-button" href="${escape(job.url)}" target="_blank" rel="noopener noreferrer">Open employer page <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M8 16 16 8M9 8h7v7"/></svg></a><span class="evidence-date">${escape(job.lane === 'international' ? 'Global remote' : 'Primary search')}</span></header><div class="file-body" tabindex="-1"><div class="file-head">${logo(job.company)}<p class="file-company">${escape(job.company)}</p><h2 id="file-title">${escape(job.title)}</h2><p class="file-meta">${escape(job.location)} · ${escape(postedLabel(job))}</p><p class="availability-note" data-note="${escape(job.id)}" role="status"${notice ? '' : ' hidden'}>${escape(notice)}</p></div><section class="file-fit" aria-label="Evidence match"><span class="score">${escape(job.fit.total)}<small>% evidence match</small></span><dl class="breakdown">${breakdown}</dl></section><section><h3>Confirm before pursuing</h3><ul>${gaps.map(gap => `<li>${escape(gap)}</li>`).join('')}<li>Annual total compensation, working hours and team culture are not verified.</li>${job.lane === 'international' ? '<li>Global remote; confirm India engagement and working hours.</li>' : ''}</ul><p class="evidence-date">An automated comparison of the full description with CV-supported experience. A research aid, not a hiring probability.</p></section><section><h3>Compensation and equity</h3>${compensationContent(job)}</section><section><h3>Employer listing</h3><div id="reader-${escape(job.id)}" class="listing-reader">${readerContent(job)}</div></section><section><h3>About ${escape(job.company)}</h3>${companyContext(job)}</section><p class="evidence-date">Exact application evidence checked ${escape(date(job.lastConfirmedOpenAt))} IST. ${escape(job.refreshState)}. Confirmations expire after 48 hours.</p></div><footer class="file-actions">${fileActions(job)}</footer>`;
}

let fileOpener = null;
function openFile(id) {
  const job = jobById(id);
  if (!job) return;
  fileOpener = deck.open ? null : document.activeElement;
  const source = deck.open ? deck.querySelector('.card .logo') : document.querySelector(`#role-${CSS.escape(id)} .logo`);
  const opening = !file.open;
  fileId = id;
  file.innerHTML = fileContent(job);
  if (!file.open) file.showModal();
  if (opening) {carry(source, file.querySelector('.file-head .logo')); fillBars(file); countUp(file.querySelector('.file-fit .score'));}
  file.querySelector('.file-body').scrollTop = 0;
  file.querySelector('.file-body').focus({preventScroll:true});
  ensureReader(job);
}

// Runs once per close, whether the browser's close event or the button got there first.
function afterFileClose() {
  if (fileId === null) return;
  const id = fileId;
  fileId = null;
  if (deck.open) {renderDeck(); return;}
  if (LIST_VIEWS.includes(view)) renderJobs();
  const target = id && document.querySelector(`#role-${CSS.escape(id)} .role-open`);
  (target || (fileOpener?.isConnected ? fileOpener : $('#heading')))?.focus({preventScroll:true});
}
file.addEventListener('close', afterFileClose);
function closeFile() {if (file.open) file.close(); afterFileClose();}

/* The review deck */
function deckQueue() {
  const filters = {...currentFilters(), lane:deckLane, savedOnly:false, showPassed:false};
  return visibleJobs(research.jobs, filters, saved).filter(job => !saved[job.id] && !passed[job.id]);
}

function card(job) {
  return `<article class="card" data-card="${escape(job.id)}"><div class="card-head">${logo(job.company)}<span>${escape(job.company)}</span>${newRoles.has(job.id) ? '<span class="tag new-tag">New</span>' : ''}</div><h3>${escape(job.title)}</h3><p class="card-meta">${escape(job.location)} · ${escape(postedLabel(job))}</p><div class="card-fit"><span class="score">${escape(job.fit.total)}<small>%</small></span><div><p>Evidence match across ${job.fit.categories.length} components</p>${strip(job)}</div></div><dl class="card-facts"><div><dt>Overlap</dt><dd>${escape(job.fit.supported.slice(0,4).join(' · ') || 'Review the match evidence')}</dd></div><div><dt>Pay</dt><dd>${escape(job.compensation?.pay?.join(' · ') || 'Range not stated')}</dd></div><div><dt>Check first</dt><dd>${escape(job.fit.gaps[0] || 'Team scope, working hours and compensation')}</dd></div></dl></article>`;
}

function renderDeck(arriving = false) {
  const queue = deckQueue();
  const progress = triageProgress(research.jobs, deckLane, saved, passed);
  $('#deck-progress').textContent = `${progress.reviewed} of ${progress.total} reviewed`;
  $('#deck-bar').max = Math.max(1, progress.total);
  $('#deck-bar').value = progress.reviewed;
  $('#deck-actions').hidden = !queue.length;
  $('#deck-card').innerHTML = queue.length ? card(queue[0]) : progress.done
    ? donePanel(progress, deckLane, arriving).replace('<button class="quiet-button" data-show-passed aria-pressed="false">Show passed roles</button>', '<button class="quiet-button" data-close-deck>Back to the field</button>')
    : `<div class="caught-up"><h2>Nothing left in this view.</h2><p>Every role matching the current filters has a decision. Clear the filters to review the rest of ${placeName(deckLane)}.</p><div class="caught-up-actions"><button class="quiet-button" data-close-deck>Back to the field</button></div></div>`;
  if (!queue.length) {const heading = deck.querySelector('.caught-up h2'); heading.tabIndex = -1; heading.focus({preventScroll:true}); if (arriving && progress.done) burst(deck.querySelector('.done-mark'));}
  else {fillBars($('#deck-card')); countUp(deck.querySelector('.card .score'));}
}

function openDeck() {
  if (!research || !laneOf(view)) return;
  deckLane = laneOf(view);
  renderDeck();
  if (!deck.open) deck.showModal();
  deckActive = true;
  deck.querySelector('[data-deck="save"]')?.focus({preventScroll:true});
}

function deckDecide(decision) {
  const current = deck.querySelector('[data-card]');
  if (!current || current.classList.contains('out-pass') || current.classList.contains('out-save')) return;
  const id = current.dataset.card;
  if (!commit(id, decision)) return;
  toast(decision === 'save' ? `Saved ${jobById(id).title}.` : `Passed on ${jobById(id).title}.`, true);
  const next = () => renderDeck(true);
  if (motion()) {current.classList.add(decision === 'save' ? 'out-save' : 'out-pass'); setTimeout(next, 250);} else next();
}

let deckActive = false;
function afterDeckClose() {
  if (!deckActive) return;
  deckActive = false;
  if (LIST_VIEWS.includes(view)) renderJobs();
  ($('[data-review]') || $('#heading')).focus({preventScroll:true});
}
deck.addEventListener('close', afterDeckClose);
dragCard($('#deck-card'), decision => deckDecide(decision));
function closeDeck() {if (deck.open) deck.close(); afterDeckClose();}

/* Profile and sources */
function weightSummary() {
  const categories = research.jobs.find(job => job.fit?.categories?.length)?.fit.categories || [];
  if (!categories.length) return 'Each role is scored on responsibilities, role alignment, tools, experience, industry and location.';
  const parts = categories.map(category => `${category.name.toLowerCase()} ${category.weight}`);
  return `Out of 100 points: ${parts.slice(0, -1).join(', ')} and ${parts.at(-1)}.`;
}

function renderProfile() {
  const profile = research.profile;
  $('#content').innerHTML = `<section class="document"><dl class="fact-list"><dt>Primary focus</dt><dd>Manager level and above: digital marketing, demand generation, growth, Head of Marketing and marketing director roles</dd><dt>Employer preference</dt><dd>${escape(profile.employerPreference)}</dd><dt>Locations</dt><dd>${escape(profile.locations.join(' · '))}${profile.locationPreferenceConfirmed ? '' : ' (provisional)'}</dd><dt>Pay target</dt><dd>${profile.minimumTotalCtcLpa === null ? 'Open. No salary threshold has been assumed.' : `₹${escape(profile.minimumTotalCtcLpa)}L annual total CTC`}</dd>${profile.marketExperience ? `<dt>Markets</dt><dd>${escape(profile.marketExperience)}</dd>` : ''}<dt>Documented experience</dt><dd>${escape(profile.experienceYears)} years through June 2026. Manager-level responsibility confirmed. Later experience needs confirmation.</dd></dl><h3>CV-supported capabilities</h3><p>${escape(Object.keys(profile.responsibilities).join(' · '))}</p><h3>Named tools</h3><p>${escape(Object.values(profile.tools).flat().join(' · '))}</p><h3>How matching works</h3><p>${escape(weightSummary())} Role alignment rewards titles naming the growth, demand, performance, paid or organic focus and downranks other specialisms such as product or field marketing without hiding them. Scores use full employer descriptions and the supplied CV evidence. Missing tools remain gaps; unknown salary never causes rejection. These are evidence heuristics, not interview probabilities or independent Career Ops ratings.</p><h3>Reading the field</h3><p>Each mark on the field is one current role. Distance from the centre follows the evidence match, and the wedge follows the specialism named in the title. A bright ring marks a saved role; a faded mark is one you passed.</p><h3>What stays out</h3><p>The source CV, real name, contact details, education history and identifying employment history are excluded from this app and its public build. No application, message or resume upload happens here. Saved and passed roles stay in this browser.</p></section>`;
}

function renderSources() {
  const observed = reliability(research.observations);
  const complete = source => ['Complete','Search complete'].includes(source.status);
  const failures = research.sources.filter(source => !complete(source)).length;
  const careerChecks = (companyResearch?.careerChecks || []).map(check => `<li><h3>${escape(check.company)} <span>${escape(check.status)}</span></h3><p>${escape(check.note)}</p><p class="research-date">Manual review: ${escape(check.checkedAt)} · ${sourceLinks([{label:'Official career source',url:check.url}])}</p></li>`).join('');
  const sources = [...research.sources].sort((a, b) => b.relevant - a.relevant || a.company.localeCompare(b.company));
  $('#content').innerHTML = `<section class="document"><p class="notice">${observed.days}/${observed.required} real IST days observed. ${failures} incomplete source${failures === 1 ? '' : 's'} in the latest scan. An unavailable source never establishes that a role is closed. Paid search calls: ${research.paidSearchCalls}.</p><h2>Hourly employer feeds</h2><p>A completed check can return zero eligible roles. Company reputation does not establish pay; only vacancy-specific published terms appear on roles.</p></section><div class="table-wrap"><table class="sources-table"><thead><tr><th scope="col">Employer</th><th scope="col">Latest check</th><th scope="col">Postings read</th><th scope="col">Eligible roles</th></tr></thead><tbody>${sources.map(source => `<tr><th scope="row"><span>${logo(source.company, true)}${escape(source.company)}</span></th><td class="${complete(source) ? '' : 'source-problem'}">${escape(source.status)}</td><td>${source.examined}</td><td>${source.relevant}</td></tr>`).join('')}</tbody></table></div><section class="document"><p class="research-date">Research checked ${escape(date(research.checkedAt))} IST. Seven calendar days cannot be certified on day one. Discovery status does not prove that a hosting deployment succeeded.</p><h2>Other major employers</h2><p>These career systems need separate checks. The notes below are dated manual observations, not hourly coverage or confirmed matches.</p><ul class="career-checks">${careerChecks || '<li>Manual career checks are unavailable. Choose Refresh to retry.</li>'}</ul></section>`;
}

function switchView(next) {
  if (LIST_VIEWS.includes(view)) viewFilters.set(view,{query:$('#search').value,location:$('#location').value,minimum:$('#minimum').value,sort:$('#sort').value});
  view = next;
  const filters = viewFilters.get(view) || {query:'',location:'all',minimum:'0',sort:'match'};
  $('#search').value = filters.query; $('#location').value = filters.location; $('#minimum').value = filters.minimum; $('#sort').value = filters.sort;
  entrance = true;
  changeView(() => {
    render();
    window.scrollTo({top:0,behavior:'instant'});
    $('#heading').tabIndex = -1; $('#heading').focus({preventScroll:true});
  });
}

function render() {
  if (!research) return;
  $('#location').closest('label').hidden = view === 'international';
  $('#filters').hidden = !LIST_VIEWS.includes(view);
  document.body.dataset.view = view;
  document.querySelectorAll('.nav').forEach(button => {
    button.classList.toggle('active', button.dataset.view === view);
    if (button.dataset.view === view) button.setAttribute('aria-current','page'); else button.removeAttribute('aria-current');
  });
  updateCounts();
  placeMarker($('nav'));
  if (LIST_VIEWS.includes(view)) return renderJobs();
  renderHero({total:0}, null, 0);
  if (view === 'profile') renderProfile(); else renderSources();
  arrive();
}

async function load() {
  $('#reload').disabled = true;
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), 15000);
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
    $('#status').innerHTML = '<p class="notice error">The published research could not be loaded. Check your connection and choose Refresh to retry.</p>';
    if (!research) {$('#content').innerHTML = ''; $('#intro').textContent = 'Research unavailable.'; $('#freshness').textContent = '';}
  } finally {
    clearTimeout(timeout);
    $('#reload').disabled = false;
    for (const control of document.querySelectorAll('.nav, #filters input, #filters select')) control.disabled = !research;
  }
}

/* Decisions from the list */
// Re-render the list, keeping the viewport anchored and focus on the same or the next role.
function renderInPlace(id, focusNext = false, control = '.role-open') {
  const rows = [...document.querySelectorAll('.row')];
  const current = document.getElementById(`role-${id}`);
  const index = rows.indexOf(current);
  const top = current ? current.getBoundingClientRect().top : 0;
  const candidates = focusNext ? [...rows.slice(index + 1), ...rows.slice(0, Math.max(index, 0)).reverse()].map(item => item.id) : [`role-${id}`];
  renderJobs();
  const target = candidates.map(item => document.getElementById(item)).find(Boolean);
  if (target) {
    if (index >= 0) window.scrollBy({top: target.getBoundingClientRect().top - top, behavior:'instant'});
    (target.querySelector(focusNext ? '.role-open' : control) || target.querySelector('.role-open')).focus({preventScroll:true});
    target.scrollIntoView({block:'nearest', behavior:'instant'});
  } else {
    const panel = document.querySelector('#content .caught-up h2, #content .empty h2');
    if (panel) {panel.tabIndex = -1; panel.focus({preventScroll:true}); panel.scrollIntoView({block:'center', behavior: motion() ? 'smooth' : 'instant'});}
  }
}

function refreshFile() {
  const job = jobById(fileId);
  if (job) file.querySelector('.file-actions').innerHTML = fileActions(job);
}

function pass(id) {
  if (!commit(id, 'pass')) return;
  const title = jobById(id).title;
  if (file.open) {closeFile(); toast(`Passed on ${title}.`, true); return;}
  const current = document.getElementById(`role-${id}`);
  const finish = () => {renderInPlace(id, true); toast(`Passed on ${title}.`, true);};
  if (current && motion() && !showPassed) foldAway(current, finish); else finish();
}

function restore(id) {
  if (!commit(id, 'clear')) return;
  if (file.open) {refreshFile(); file.querySelector('[data-pass]')?.focus();} else renderInPlace(id, false, '[data-pass]');
  toast(`${jobById(id).title} is back in the list.`, true);
}

function toggleSave(id) {
  const saving = !saved[id];
  if (!commit(id, saving ? 'save' : 'clear')) return;
  if (file.open) {refreshFile(); file.querySelector('[data-save]')?.focus();}
  else renderInPlace(id, view === 'saved' && !saving, '[data-save]');
  if (saving) {
    const origin = file.open ? file.querySelector('[data-save]') : document.querySelector(`#role-${CSS.escape(id)} [data-save]`);
    if (file.open) bump(origin); else flyTo(origin, $('.nav[data-view="saved"] svg'));
  }
  toast(saving ? 'Saved on this device.' : 'Removed from saved.', true);
}

function undo() {
  if (!lastDecision) return;
  const {id, before} = lastDecision;
  lastDecision = null;
  if (!persist(before)) return;
  if (file.open) refreshFile();
  else if (deck.open) {renderDeck(); deck.querySelector('[data-deck="save"]')?.focus({preventScroll:true});}
  else if (LIST_VIEWS.includes(view)) {
    renderJobs();
    const current = document.getElementById(`role-${id}`);
    if (current) {current.scrollIntoView({block:'center', behavior:'instant'}); current.querySelector('.role-open').focus({preventScroll:true});}
  }
  toast('Decision undone.');
}

function toggleShortcuts(force) {
  const panel = $('#shortcuts');
  const open = force ?? panel.hidden;
  panel.hidden = !open;
  $('#shortcuts-toggle').setAttribute('aria-expanded', String(open));
  if (open) panel.scrollIntoView({block:'center', behavior:'instant'});
}

document.addEventListener('keydown', event => {
  if (event.defaultPrevented || event.metaKey || event.ctrlKey || event.altKey || !research) return;
  if (event.target.closest('input, select, textarea, [contenteditable]')) return;
  const key = event.key.toLowerCase();
  if (key === 'u') {event.preventDefault(); undo(); return;}
  if (file.open) {
    if (key === 's') {event.preventDefault(); toggleSave(fileId);}
    if (key === 'x') {event.preventDefault(); if (passed[fileId] && !saved[fileId]) restore(fileId); else pass(fileId);}
    return;
  }
  if (deck.open) {
    if (key === 's' || event.key === 'ArrowRight') {event.preventDefault(); deckDecide('save');}
    if (key === 'x' || event.key === 'ArrowLeft') {event.preventDefault(); deckDecide('pass');}
    if (key === 'o') {event.preventDefault(); const current = deck.querySelector('[data-card]'); if (current) openFile(current.dataset.card);}
    return;
  }
  if (event.key === '?' || (event.shiftKey && (event.key === '/' || event.code === 'Slash'))) {event.preventDefault(); toggleShortcuts(); return;}
  if (event.key === 'Escape' && !$('#shortcuts').hidden) {toggleShortcuts(false); $('#shortcuts-toggle').focus(); return;}
  if (!LIST_VIEWS.includes(view)) return;
  if (key === 'r' && $('[data-review]')) {event.preventDefault(); openDeck(); return;}
  const openers = [...document.querySelectorAll('.row .role-open')];
  if (!openers.length) return;
  const current = event.target.closest?.('.row');
  const index = current ? openers.indexOf(current.querySelector('.role-open')) : -1;
  if (key === 'j' || key === 'k') {
    event.preventDefault();
    const next = openers[Math.min(openers.length - 1, Math.max(0, index < 0 ? 0 : index + (key === 'j' ? 1 : -1)))];
    next.focus({preventScroll:true});
    next.closest('.row').scrollIntoView({block:'nearest', behavior: motion() ? 'smooth' : 'instant'});
    return;
  }
  // Decisions act only on the role that has focus, never on an off-screen default.
  if (!current || !['s','x','o'].includes(key)) return;
  event.preventDefault();
  if (key === 's') current.querySelector('[data-save]')?.click();
  if (key === 'x') current.querySelector('[data-pass], [data-restore]')?.click();
  if (key === 'o') openFile(current.dataset.jobId);
});

document.addEventListener('error', event => {
  const image = event.target;
  if (image.classList?.contains('logo-img')) {
    const tile = image.parentElement;
    tile.classList.add('monogram'); tile.setAttribute('aria-hidden','true'); tile.textContent = image.dataset.monogram;
  }
}, true);

document.addEventListener('toggle', event => {
  const id = event.target.dataset?.companyContext;
  if (id) {if (event.target.open) companyExpanded.add(id); else companyExpanded.delete(id);}
}, true);

document.addEventListener('click', event => {
  const button = event.target.closest('button');
  if (!button) return;
  const data = button.dataset;
  if (data.view) {closeDeck(); switchView(data.view);}
  if ('reset' in data) {if (view === 'saved') view = 'jobs'; $('#search').value = ''; $('#minimum').value = '0'; $('#location').value = 'all'; $('#sort').value = 'match'; showPassed = false; render();}
  if ('undo' in data) undo();
  if ('review' in data) openDeck();
  if ('closeDeck' in data) closeDeck();
  if ('closeFile' in data) closeFile();
  if (data.deck === 'open') {const current = deck.querySelector('[data-card]'); if (current) openFile(current.dataset.card);}
  if (data.deck === 'save' || data.deck === 'pass') deckDecide(data.deck);
  if ('showPassed' in data) {showPassed = !showPassed; renderJobs(); ($('.roles .role-open') || $('[data-show-passed]'))?.focus({preventScroll:true});}
  if (data.open) openFile(data.open);
  if (data.pass) pass(data.pass);
  if (data.restore) restore(data.restore);
  if (data.save) toggleSave(data.save);
  if (data.readerRetry) {
    const job = jobById(data.readerRetry);
    if (job) {
      clearReaderCache(); readerStates.delete(job.id);
      const target = document.getElementById(`reader-${job.id}`);
      target.innerHTML = readerContent(job); target.tabIndex = -1; target.focus({preventScroll:true});
      ensureReader(job, true);
    }
  }
});

/* Field interactions: a pointer convenience; the list below carries the same roles for keyboards and screen readers. */
const map = $('#map');
const tip = $('#map-tip');
map.addEventListener('click', event => {
  const node = event.target.closest('.node');
  if (node) openFile(node.dataset.node);
});
map.addEventListener('pointerover', event => {
  const node = event.target.closest('.node');
  const job = node && jobById(node.dataset.node);
  if (!job) {tip.hidden = true; return;}
  const scale = map.getBoundingClientRect().width / FIELD.size;
  tip.innerHTML = `<strong>${escape(job.title)}</strong><span>${escape(job.company)} · ${escape(job.fit.total)}% match${saved[job.id] ? ' · saved' : passed[job.id] ? ' · passed' : ''}</span>`;
  tip.style.left = `${Number(node.dataset.x) * scale}px`;
  tip.style.top = `${Number(node.dataset.y) * scale}px`;
  tip.hidden = false;
});
map.addEventListener('pointerleave', () => {tip.hidden = true;});
// Pointing at a role in the list lights its mark on the field.
const light = (row, on) => map.querySelector(`[data-node="${CSS.escape(row.dataset.jobId)}"]`)?.classList.toggle('is-lit', on);
$('#content').addEventListener('pointerover', event => {const row = event.target.closest('.row'); if (row && !row.contains(event.relatedTarget)) light(row, true);});
$('#content').addEventListener('pointerout', event => {const row = event.target.closest('.row'); if (row && !row.contains(event.relatedTarget)) light(row, false);});
window.addEventListener('resize', () => placeMarker($('nav')));

$('.brand').addEventListener('click', event => {event.preventDefault(); if (research) switchView('jobs');});
$('#reload').addEventListener('click', load);
$('#shortcuts-toggle').addEventListener('click', () => toggleShortcuts());
$('#search').addEventListener('input', renderJobs);
for (const id of ['#location','#minimum','#sort']) $(id).addEventListener('change', renderJobs);
load();
