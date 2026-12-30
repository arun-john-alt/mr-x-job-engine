import {isFresh, visibleJobs, loadSaved, availabilityNotice, postedTime, newSinceLastVisit, loadPassed, triageProgress, decide, sourceState, ago, staleness, cadence, readSnapshot, writeSnapshot, drawable, recoverSaved, STATUSES, loadTracker, track, untrack, syncTracker, unlisted, safeUrl, dayOnly, statusCounts, setStatus, setNote, copyList, parseRoute, routeHash, pageTitle, stampLabel, recentNews} from './model.js';
import {loadListing, safeDescription, clearReaderCache, ListingUnavailableError} from './reader.js';
import {SECTORS, FIELD, radiusFor, arrange, wedges} from './map.js';
import {createField} from './field3d.js';
import {riseWords, countUp, revealRows, foldAway, flyTo, bump, carry, fillBars, burst, placeMarker, changeView, dragCard} from './motion.js';

const $ = selector => document.querySelector(selector);
const escape = text => String(text ?? '').replace(/[&<>"']/g, character => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[character]));
const motion = () => window.matchMedia('(prefers-reduced-motion: no-preference)').matches;
const plural = (count, word) => `${count} ${word}${count === 1 ? '' : 's'}`;
const LIST_VIEWS = ['jobs','international','saved'];

let research;
let companyResearch;
// Company research arrives after the roles: 'loading', then 'ready' or 'failed'.
let companyState = 'loading';
let sourcesExpanded = false;
let fileJob = null;
let view = 'jobs';
let storage;
try {storage = window.localStorage;} catch {storage = null;}
let passed = loadPassed(storage);
// One record per saved role, so a role that leaves the feed stays on the shortlist with its status and note.
let tracker = storage ? loadTracker(storage) : {};
// An unreadable saved list is rebuilt from the records, never taken as "nothing saved".
let saved = storage ? recoverSaved(storage, tracker) : {};
let showPassed = false;
let logos = {};
let lastDecision = null;
let newRoles = new Set();
let fileId = null;
// The ids of the list the open file came from, in its order, for Previous and Next.
let fileList = [];
let deckLane = 'primary';
// The role on the review card.
let deckJob = null;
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
// The open file and the card under review keep their role even if a background refresh no longer lists it.
const known = id => jobById(id) || (fileJob?.id === id ? fileJob : null) || (deckJob?.id === id ? deckJob : null);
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

// True when a decision, status or note has changed since the list was drawn. A dialog that closes without one leaves the list as it is.
let listStale = false;

function persist(next) {
  try {
    if (!storage) throw new Error('Storage unavailable');
    storage.setItem('mr.x.saved', JSON.stringify(next.saved));
    storage.setItem('mr.x.passed', JSON.stringify(next.passed));
    storage.setItem('mr.x.tracker', JSON.stringify(next.tracker));
    saved = next.saved; passed = next.passed; tracker = next.tracker; listStale = true; updateCounts();
    return true;
  } catch {
    toast('This browser could not keep that decision. Check storage permissions.');
    return false;
  }
}

// One place for every decision, so undo always restores the exact previous state.
function commit(id, decision) {
  const before = {saved:{...saved}, passed:{...passed}, record:tracker[id], order:Object.keys(tracker)};
  const job = known(id);
  const next = decide(saved, passed, id, decision);
  next.tracker = decision === 'save' && job ? track(tracker, job) : untrack(tracker, id);
  if (!persist(next)) return false;
  lastDecision = {id, before};
  return true;
}

// Status and note changes are kept as they are made; they are not decisions, so Undo leaves them alone.
function keepTracker(next) {
  try {
    if (!storage) throw new Error('Storage unavailable');
    storage.setItem('mr.x.tracker', JSON.stringify(next));
    tracker = next; listStale = true;
    return true;
  } catch {
    toast('This browser could not keep that. Check storage permissions.');
    return false;
  }
}

// After every load: saved ids from before records existed gain one, and listed roles refresh what is remembered of them.
function adoptTracker() {
  const next = syncTracker(tracker, saved, research.jobs);
  if (JSON.stringify(next) === JSON.stringify(tracker)) return;
  tracker = next;
  try {storage?.setItem('mr.x.tracker', JSON.stringify(next));} catch {}
}

function trackControls(id) {
  const record = tracker[id];
  if (!record) return '';
  const name = escape(`${record.snapshot.title} at ${record.snapshot.company}`);
  return `<span class="track"><label class="track-status"><span class="sr-only">Status of ${name}</span><select data-status="${escape(id)}">${STATUSES.map(status => `<option${status === record.status ? ' selected' : ''}>${status}</option>`).join('')}</select></label><label class="track-note"><span class="sr-only">Note on ${name}</span><input type="text" data-note-for="${escape(id)}" maxlength="160" placeholder="Add a note" autocomplete="off" value="${escape(record.note)}"></label></span>`;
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
  $('#saved-count').textContent = Object.keys(tracker).length || '';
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
  return `<span class="decision">${passButton}<button class="save" data-save="${escape(job.id)}" aria-pressed="${isSaved}" aria-label="${isSaved ? 'Saved:' : 'Save'} ${name}">${isSaved ? 'Saved' : 'Save'}</button></span>`;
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
  out:'<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M8 16 16 8M9 8h7v7"/></svg>',
  prev:'<svg viewBox="0 0 24 24" aria-hidden="true"><path d="m14 6-6 6 6 6"/></svg>',
  next:'<svg viewBox="0 0 24 24" aria-hidden="true"><path d="m10 6 6 6-6 6"/></svg>',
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
  return `<article class="row${isPassed ? ' is-passed' : ''}" id="role-${escape(job.id)}" data-job-id="${escape(job.id)}">${logo(job.company)}<div class="row-main"><p class="availability-note" role="status"${notice ? '' : ' hidden'}>${escape(notice)}</p><h3><button class="role-open" data-open="${escape(job.id)}" aria-haspopup="dialog" aria-label="Open ${escape(job.title)} at ${escape(job.company)}">${escape(job.title)}</button>${tag}</h3><p class="row-company">${escape(job.company)}</p><ul class="row-facts">${facts}</ul>${signals ? `<p class="row-signals">${signals}</p>` : ''}${view === 'saved' ? trackControls(job.id) : ''}</div><div class="row-fit"><span class="score" aria-label="${escape(job.fit.total)} percent evidence match">${escape(job.fit.total)}<small>%</small></span><span class="score-label">match</span></div>${decisionButtons(job, view !== 'saved')}</article>`;
}

// A saved role the fresh data no longer lists: what was remembered of it, its status, and the way out to the employer.
function unlistedRow(item) {
  const {id, snapshot} = item;
  const name = `${escape(snapshot.title)} at ${escape(snapshot.company)}`;
  const seen = item.lastSeenAt ? new Date(item.lastSeenAt).toLocaleDateString('en-IN', {timeZone:'Asia/Kolkata', day:'numeric', month:'short', year:'numeric'}) : '';
  const link = snapshot.url ? `<a class="pass" href="${escape(snapshot.url)}" target="_blank" rel="noopener noreferrer" aria-label="Employer page for ${name}">Employer page ${ICON.out}</a>` : '';
  return `<article class="row unlisted" id="role-${escape(id)}">${logo(snapshot.company)}<div class="row-main"><h3>${escape(snapshot.title)}</h3><p class="row-company">${escape(snapshot.company)}</p><ul class="row-facts"><li>${ICON.age}${seen ? `Last seen ${escape(seen)}` : 'Last seen date not kept'}</li>${snapshot.location ? `<li>${ICON.place}<span class="sr-only">Location: </span>${escape(shortPlace(snapshot.location))}</li>` : ''}</ul>${trackControls(id)}</div><span class="decision">${link}<button class="save" data-save="${escape(id)}" aria-label="Remove ${name}">Remove</button></span></article>`;
}

function savedIntro() {
  const counts = statusCounts(tracker);
  const chips = STATUSES.filter(status => counts[status]).map(status => `<li><b>${counts[status]}</b>${status}</li>`).join('');
  return chips ? `<ul class="status-chips">${chips}</ul>` : '';
}

/* The field */
// Saving, passing and closing a file redraw the same employers, so the last placement is kept until the set changes.
let placed = {key:null};
function arranged(points) {
  const key = JSON.stringify(points);
  if (key !== placed.key) placed = {key, ...arrange(points)};
  return placed;
}

function renderMap(pool, lane) {
  const centre = FIELD.size / 2;
  // The field draws one mark per employer, so each employer is placed once, at its strongest role.
  const best = new Map();
  for (const job of pool) if (!best.has(job.company) || job.fit.total > best.get(job.company).fit.total) best.set(job.company, job);
  const points = [...best.values()].map(job => ({id:job.id, title:job.title, fit:job.fit.total}));
  const spans = wedges(points);
  // Marks shrink as the field fills so they keep their own space.
  const {node:markSize, nodes:places} = arranged(points);
  const radians = degrees => degrees * Math.PI / 180;
  const centre2 = new Map(places.map(place => [best.get(pool.find(item => item.id === place.id).company).company, place]));
  const nodes = pool.map(job => {
    const place = centre2.get(job.company);
    const x = place.x - centre, z = place.y - centre, top = best.get(job.company).fit.total;
    // Stronger matches stand taller as well as closer.
    return {id:job.id, company:job.company, fit:job.fit.total, x, z, angle:Math.atan2(z, x), height:16 + Math.max(0, top - 35) / 65 * 44, logo:logoFile(job.company), monogram:monogram(job.company),
      saved:Boolean(saved[job.id]), passed:!saved[job.id] && Boolean(passed[job.id]), isNew:newRoles.has(job.id)};
  });
  const first = !mapShown.has(lane);
  mapShown.add(lane);
  field3d.set({
    nodes, radius:markSize, outer:FIELD.outer + 8, mid:radiusFor(70), core:30,
    rings:[90,70,50].map(fit => ({radius:radiusFor(fit), best:fit === 90, label:`${fit}%`})),
    spokes:spans.map(({from}) => radians(from)),
    labels:SECTORS.map((sector, index) => ({angle:radians((spans[index].from + spans[index].to) / 2), text:sector.label})),
  }, first);
  $('#map-tip').hidden = true;
}

// When the employers were last checked, how long ago that is, and a plain word when the next check is late.
function renderFreshness() {
  const {level, label} = staleness(research.checkedAt);
  const words = {late:' · the next check is overdue', expired:' · checks have stopped'}[level] || '';
  $('#freshness').textContent = `Checked ${stampLabel(research.checkedAt)}${label ? ` · ${label}` : ''}${words}`;
  $('#freshness').classList.toggle('is-late', Boolean(words));
}

function renderHero(progress, lane, undecided) {
  const hero = $('#hero');
  const titles = {jobs:'X marks <em>the spot</em>', international:'Further <em>afield</em>', saved:'Worth a <em>second look</em>', profile:'The x <em>factor</em>', sources:'Show your <em>working</em>'};
  $('#heading').innerHTML = titles[view];
  hero.classList.toggle('solo', !['jobs','international'].includes(view));
  // Only feeds that were read to the end count as checked.
  const feeds = research.sources.filter(source => sourceState(source.status) === 'read').length;
  const fresh = lane ? research.jobs.filter(job => isFresh(job) && (job.lane || 'primary') === lane && newRoles.has(job.id)).length : 0;
  const stat = (number, label) => `<div><b class="count">${escape(number)}</b><span>${label}</span></div>`;
  // Three numbers instead of a sentence; the detail lives in Profile and Sources.
  const intro = {
    jobs:`<div class="stats">${stat(progress.total, 'roles')}${stat(feeds, 'employers checked')}${fresh ? stat(fresh, 'new') : ''}</div>`,
    international:`<div class="stats">${stat(progress.total, 'remote, open to India')}${stat(feeds, 'employers checked')}${fresh ? stat(fresh, 'new') : ''}</div>`,
    saved:savedIntro(), profile:'', sources:'',
  };
  $('#intro').innerHTML = intro[view];
  renderFreshness();
  $('#hero-triage').innerHTML = !lane || !progress.total ? '' : `<div class="triage"><div class="hero-cta">${undecided ? `<button class="cta" data-review>${progress.reviewed ? `Continue review · ${undecided} left` : `Review ${plural(undecided, 'role')}`} <kbd>R</kbd></button>` : progress.kept ? `<button class="cta" data-view="saved">Open ${plural(progress.kept, 'saved role')}</button>` : ''}<div class="triage-count"><progress max="${progress.total}" value="${progress.reviewed}" aria-label="Roles reviewed in ${placeName(lane)}">${progress.reviewed} of ${progress.total}</progress><span><strong>${progress.reviewed} of ${progress.total}</strong> reviewed${progress.kept ? ` · ${progress.kept} saved` : ''}${progress.skipped ? ` · <button class="text-button" data-show-passed aria-pressed="${showPassed}">${showPassed ? 'hide passed' : `${progress.skipped} passed`}</button>` : ''}</span></div></div></div>`;
}

function currentFilters() {
  return {query:$('#search').value, location:view === 'international' ? 'all' : $('#location').value, minimum:Number($('#minimum').value), sort:$('#sort').value, passed, showPassed, savedOnly:view === 'saved', lane:laneOf(view)};
}

function donePanel(progress, lane, arriving) {
  return `<div class="caught-up${arriving ? ' arrive' : ''}"><svg class="done-mark" viewBox="0 0 48 48" aria-hidden="true"><circle cx="24" cy="24" r="22"/><path d="m15 25 6 6 12-13"/></svg><h2>That’s every one in ${placeName(lane)}</h2><p>${progress.kept} saved for a closer look, ${progress.skipped} passed. Employers are checked ${cadence(research.observations)}; anything new comes back here marked New.</p><div class="caught-up-actions">${progress.kept ? `<button class="quiet-button" data-view="saved">Open ${plural(progress.kept, 'saved role')}</button>` : ''}<button class="quiet-button" data-show-passed aria-pressed="false">Show passed roles</button></div></div>`;
}

// A collection with nothing in it is not the filters' doing: say what is known and offer what can help.
function nothingConfirmed(lane) {
  const anywhere = research.jobs.some(job => isFresh(job));
  const age = ago(research.checkedAt);
  return `<div class="empty"><h2>${anywhere ? `Nothing confirmed in ${placeName(lane)} right now` : 'No confirmed roles right now'}</h2><p>No ${anywhere ? 'role here' : 'role'} has been confirmed by an employer feed in the last 48 hours. Employers were last checked ${escape(stampLabel(research.checkedAt))}${age ? `, ${age}` : ''}; roles return after the next check that finds them.</p><div class="caught-up-actions"><button class="quiet-button" data-reload>Refresh</button><button class="quiet-button" data-view="sources">See the sources</button></div></div>`;
}

function renderJobs() {
  listStale = false;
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
  // Saved also lists what the fresh data no longer carries; the search box reaches those by title and company.
  const query = filters.query.trim().toLowerCase();
  const gone = view === 'saved' ? unlisted(tracker, research.jobs).filter(item => `${item.snapshot.company} ${item.snapshot.title}`.toLowerCase().includes(query)) : [];
  const summary = `<div class="summary"><strong role="status">${allDone ? `All ${plural(progress.total, 'role')} reviewed` : view === 'saved' ? `${jobs.length + gone.length} saved` : plural(jobs.length, 'role')}</strong>${view === 'saved' && jobs.length + gone.length ? '<button class="quiet-button" data-copy-list>Copy list</button>' : ''}</div>`;
  const hidden = progress.skipped && !showPassed && view !== 'saved';
  const shortlistEmpty = view === 'saved' && !Object.keys(tracker).length;
  const empty = lane && !progress.total ? nothingConfirmed(lane) : `<div class="empty"><h2>${shortlistEmpty ? 'Your shortlist starts here' : 'Nothing matches these filters'}</h2><p>${shortlistEmpty ? 'Save a role from Discover and it waits here with its evidence and employer listing.' : hidden ? `${plural(progress.skipped, 'passed role')} ${progress.skipped === 1 ? 'is' : 'are'} hidden and may match. Try a broader title, remove a filter or show passed roles.` : 'Try a broader title or remove the match filter. Only roles confirmed within the last 48 hours appear here.'}</p><div class="caught-up-actions">${hidden ? '<button class="quiet-button" data-show-passed aria-pressed="false">Show passed roles</button>' : ''}<button class="quiet-button" data-reset>${shortlistEmpty ? 'Browse current roles' : 'Clear filters'}</button></div></div>`;
  $('#content').innerHTML = summary + (allDone ? donePanel(progress, lane, arriving) : jobs.length || gone.length ? `${jobs.length ? `<div class="roles">${jobs.map(row).join('')}</div>` : ''}${gone.length ? `<h2 class="group-title">No longer listed</h2><div class="roles">${gone.map(unlistedRow).join('')}</div>` : ''}` : empty);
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
// A calendar day reads like every other date on the page and keeps its ISO form for machines; any other text is shown as it is.
const dated = value => dayOnly(value) ? `<time datetime="${escape(value)}">${escape(stampLabel(value))}</time>` : escape(value);
function readerContent(job) {
  const state = readerStates.get(job.id);
  if (!state || state.status === 'loading') return '<p class="reader-status" role="status">Loading the complete employer listing…</p>';
  if (state.status === 'error') return `<p class="notice error">${state.unavailable ? 'This exact listing is missing from the current employer feed. Availability is unconfirmed; the vacancy is not marked closed.' : 'The employer listing could not be loaded here. Retry the request or check the employer page. A failed request does not establish closure.'} Your last verified match is on the Overview and Match tabs.</p><button class="quiet-button" data-reader-retry="${escape(job.id)}">Retry employer listing</button>`;
  const details = state.content;
  return `<dl class="listing-facts">${details.facts.map(([label,value]) => `<div><dt>${escape(label)}</dt><dd>${dated(value)}</dd></div>`).join('')}</dl><div class="employer-description">${safeDescription(details.html,details.plain)}</div>${job.capturedDescription ? `<p class="evidence-date">Employer text checked ${escape(stampLabel(job.lastConfirmedOpenAt))}</p>` : `<p class="evidence-date">Loaded from the employer ${escape(stampLabel(state.loadedAt))}</p><button class="quiet-button" data-reader-retry="${escape(job.id)}">Refresh employer text</button>`}`;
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
  if (!company) return `<p class="reader-status" role="status">${companyResearch ? 'Not researched yet. Company research is written by hand and this employer was listed after the last review.' : companyState === 'loading' ? 'Loading company research…' : 'Company research could not be loaded. Choose Refresh to retry.'}</p>`;
  // Each employer carries its own review date; older entries fall back to the file's.
  const reviewed = company.reviewedAt || companyResearch.reviewedAt;
  const age = Date.now() - new Date(reviewed).getTime();
  // Older items stay in the file until the next review; the page stops calling them recent.
  const news = recentNews(company.news, companyResearch.newsWindowDays);
  const stale = !Number.isFinite(age) || age < 0 || age >= 7 * 86400000;
  return `<div class="company-context"><dl class="company-facts">${company.facts.map(fact => `<div><dt>${escape(fact.label)} <span>${escape(fact.status)}</span></dt><dd><p>${escape(fact.text)}</p>${fact.sources.length ? `<div class="research-sources">${sourceLinks(fact.sources)}</div>` : ''}</dd></div>`).join('')}</dl>${news.length ? `<h4>Recent news</h4><ul class="company-news">${news.map(item => `<li>${dated(item.date)}<p>${escape(item.text)}</p>${sourceLinks([{label:item.source,url:item.url}])}</li>`).join('')}</ul>` : ''}<h4>Ask the recruiter</h4><ul class="ask"><li>Hiring entity and reporting line</li><li>Funded headcount and team turnover</li><li>Working hours</li><li>Equity: instrument, grant, vesting, exercise cost</li></ul><p class="evidence-date">Public sources, reviewed ${escape(stampLabel(reviewed))}${stale ? ' · over 7 days old' : ''}</p><details class="research-methodology"><summary>How this was researched</summary><p>${escape(companyResearch.methodology)}</p></details></div>`;
}

function compensationContent(job) {
  const terms = job.compensation;
  const tile = (label, value, stated) => `<div class="tile${stated ? ' stated' : ''}"><dt>${label}</dt><dd>${value}</dd></div>`;
  if (!terms?.pay?.length && !terms?.equity?.length) return '<p class="quiet-line">Pay and equity not published</p>';
  return `<h3>Pay and equity</h3><dl class="tiles">${tile('Pay', terms?.pay?.length ? escape(terms.pay.join(' · ')) : 'Not published', terms?.pay?.length)}${tile('Equity', terms?.equity?.length ? terms.equity.map(item => escape(item.label)).join(' · ') : 'Not stated', terms?.equity?.length)}</dl>`;
}

function fileActions(job) {
  const url = safeUrl(job.url);
  return `${decisionButtons(job, true)}${url ? `<a class="apply" href="${escape(url)}" target="_blank" rel="noopener noreferrer">Employer page ${ICON.out}</a>` : ''}`;
}

// Previous and Next walk the list the file was opened from.
function fileSteps(id) {
  const ids = fileList.filter(item => known(item));
  const index = ids.indexOf(id);
  const step = (delta, label, icon, key) => `<button class="quiet-button step" data-file-step="${delta}" aria-label="${label}"${ids[index + delta] ? '' : ' aria-disabled="true"'}>${ICON[icon]}<kbd>${key}</kbd></button>`;
  if (ids.length < 2) return '<span></span>';
  return `<div class="file-steps">${step(-1, 'Previous', 'prev', 'K')}${step(1, 'Next', 'next', 'J')}<span class="file-position">${index + 1} of ${ids.length}</span></div>`;
}

function stepFile(delta, viaButton = false) {
  const ids = fileList.filter(item => known(item));
  const next = ids[ids.indexOf(fileId) + delta];
  if (!next) return;
  openFile(next);
  // Focus stays on the button that was pressed, even at the end of the list, so repeating Enter never turns back.
  if (viaButton) file.querySelector(`[data-file-step="${delta}"]`)?.focus({preventScroll:true});
}

// The role file is four short panels behind tabs; only one is on screen at a time.
const FILE_TABS = [['overview','Overview'],['match','Match'],['listing','Listing'],['company','Company']];
let fileTab = 'overview';

function showFileTab(name, focus = false) {
  fileTab = FILE_TABS.some(([key]) => key === name) ? name : 'overview';
  file.querySelectorAll('[data-file-tab]').forEach(tab => {
    const on = tab.dataset.fileTab === fileTab;
    tab.setAttribute('aria-selected', String(on)); tab.tabIndex = on ? 0 : -1;
    if (on && focus) tab.focus({preventScroll:true});
  });
  file.querySelectorAll('[data-file-panel]').forEach(panel => {panel.hidden = panel.dataset.filePanel !== fileTab;});
  // The top of the file, unless its header fills most of a small screen: then the tab strip leads, with the chosen panel under it.
  const body = file.querySelector('.file-body'), strip = file.querySelector('.file-tabs');
  if (body) {
    body.scrollTop = 0;
    const above = strip.getBoundingClientRect().top - body.getBoundingClientRect().top;
    if (above > body.clientHeight / 2) body.scrollTop = above;
  }
  if (fileTab === 'match') fillBars(file.querySelector('[data-file-panel="match"]'));
}

function fileContent(job) {
  const notice = availabilityNotice(job, readerStates.get(job.id)?.unavailable);
  const breakdown = job.fit.categories.map(category => `<div><dt>${escape(category.name)}</dt><span class="points">${escape(category.points)}/${escape(category.weight)}</span><svg class="bar" viewBox="0 0 100 5" preserveAspectRatio="none" aria-hidden="true"><rect class="track" width="100" height="5" rx="1"/><rect class="fill" width="${(100 * category.points / category.weight).toFixed(1)}" height="5" rx="1"/></svg><dd>${escape(category.evidence)}</dd></div>`).join('');
  const fact = (icon, text, label) => text ? `<li>${ICON[icon]}<span class="sr-only">${label}: </span>${escape(text)}</li>` : '';
  const facts = fact('place', job.location, 'Location') + fact('age', shortAge(job), 'Posted') + fact('years', yearsAsked(job), 'Experience asked');
  const matches = job.fit.supported.map(item => `<li>${escape(item)}</li>`).join('');
  const checks = job.fit.gaps.map(gap => `<li>${ICON.check}<span>${escape(gap)}</span></li>`).join('');
  const tabs = FILE_TABS.map(([key, label], index) => `<button role="tab" id="file-tab-${key}" data-file-tab="${key}" aria-controls="file-panel-${key}" aria-selected="${key === fileTab}" tabindex="${key === fileTab ? 0 : -1}">${label}<kbd>${index + 1}</kbd></button>`).join('');
  const panel = (key, content) => `<section role="tabpanel" id="file-panel-${key}" data-file-panel="${key}" aria-labelledby="file-tab-${key}"${key === fileTab ? '' : ' hidden'}>${content}</section>`;
  return `<header class="file-top">${fileSteps(job.id)}<button class="quiet-button" data-close-file>Close <kbd>Esc</kbd></button></header><div class="file-body" tabindex="-1"><div class="file-head">${logo(job.company)}<p class="file-company">${escape(job.company)}${job.lane === 'international' ? '<span class="tag">Global remote</span>' : ''}</p><h2 id="file-title">${escape(job.title)}</h2><ul class="row-facts">${facts}</ul><p class="availability-note" data-note="${escape(job.id)}" role="status"${notice ? '' : ' hidden'}>${escape(notice)}</p><div class="file-track">${trackControls(job.id)}</div></div><div class="file-tabs" role="tablist" aria-label="Role file sections">${tabs}</div>${
    panel('overview', `<div class="file-fit"><span class="score">${escape(job.fit.total)}<small>% match</small></span>${strip(job)}</div>${matches ? `<h3>Matches</h3><ul class="chips">${matches}</ul>` : ''}${checks ? `<h3>Check first</h3><ul class="checks">${checks}</ul>` : ''}${compensationContent(job)}`)}${
    panel('match', `<dl class="breakdown">${breakdown}</dl>`)}${
    panel('listing', `<div id="reader-${escape(job.id)}" class="listing-reader">${readerContent(job)}</div>`)}${
    panel('company', companyContext(job))}<p class="evidence-date file-stamp">Confirmed open ${escape(stampLabel(job.lastConfirmedOpenAt))}</p></div><footer class="file-actions">${fileActions(job)}</footer>`;
}

let fileOpener = null;
function openFile(id, record = true) {
  const job = known(id);
  if (!job) return;
  const opening = !file.open;
  if (opening) {
    fileOpener = deck.open ? null : document.activeElement;
    // Read from the data, not the page: the rows of a view that is still arriving belong to the one being left.
    const ids = (deck.open ? deckQueue() : LIST_VIEWS.includes(view) ? visibleJobs(research.jobs, currentFilters(), saved) : []).map(item => item.id);
    fileList = ids.includes(id) ? ids : [id];
    fileTab = 'overview';
  }
  const source = !opening ? null : deck.open ? deck.querySelector('.card .logo') : document.querySelector(`#role-${CSS.escape(id)} .logo`);
  fileId = id; fileJob = job;
  needCompanies();
  // The toast may be sitting inside this dialog from an earlier decision; rewriting the dialog must not take it along.
  const note = $('#toast');
  if (file.contains(note)) document.body.append(note);
  file.innerHTML = fileContent(job);
  if (!file.open) file.showModal();
  // Nobody can see the radar behind a dialog, so it stops drawing until the dialog closes.
  field3d?.hold?.(true);
  if (note.classList.contains('visible')) file.append(note);
  if (opening) {carry(source, file.querySelector('.file-head .logo')); countUp(file.querySelector('.file-fit .score'));}
  fillBars(file);
  file.querySelector('.file-body').scrollTop = 0;
  file.querySelector('.file-body').focus({preventScroll:true});
  ensureReader(job);
  // Opening adds one history entry; walking to the next role rewrites it, so Back always closes the file in one step.
  if (record) settled(() => {
    if (history.state?.role) history.replaceState({...history.state, role:id}, '', routeHash(view, id));
    else history.pushState({view, role:id, deck:deck.open, pushed:true}, '', routeHash(view, id));
  });
  syncTitle();
}

// Runs once per close, whether the browser's close event or the button got there first.
function afterFileClose() {
  if (fileId === null) return;
  const id = fileId;
  fileId = null; fileJob = null;
  if (file.contains($('#toast'))) (deck.open ? deck : document.body).append($('#toast'));
  leave('role');
  field3d?.hold?.(file.open || deck.open);
  if (deck.open) {renderDeck(); return;}
  if (listStale && LIST_VIEWS.includes(view)) renderJobs();
  const target = id && document.querySelector(`#role-${CSS.escape(id)} .role-open`);
  (target || (fileOpener?.isConnected ? fileOpener : $('#heading')))?.focus({preventScroll:true});
}
// A close event is queued, so it can arrive after the dialog has been opened again for another role. closeFile() has
// already finished that close; only a close the browser made on its own still needs finishing here.
file.addEventListener('close', () => {if (!file.open) afterFileClose();});
function closeFile() {if (file.open) file.close(); afterFileClose();}
// Escape arrives as a cancel request. Closing here keeps the list, the address and focus in step even where the browser does not follow up with a close event.
file.addEventListener('cancel', event => {event.preventDefault(); closeFile();});

/* The review deck */
function deckQueue() {
  const filters = {...currentFilters(), lane:deckLane, savedOnly:false, showPassed:false};
  return visibleJobs(research.jobs, filters, saved).filter(job => !saved[job.id] && !passed[job.id]);
}

function card(job) {
  return `<article class="card" data-card="${escape(job.id)}"><div class="card-head">${logo(job.company)}<span>${escape(job.company)}</span>${newRoles.has(job.id) ? '<span class="tag new-tag">New</span>' : ''}</div><h3>${escape(job.title)}</h3><p class="card-meta">${escape([shortPlace(job.location), shortAge(job), yearsAsked(job)].filter(Boolean).join(' · '))}</p><div class="card-fit"><span class="score">${escape(job.fit.total)}<small>%</small></span><div>${strip(job)}</div></div><dl class="card-facts">${job.fit.supported.length ? `<div><dt>Matches</dt><dd>${escape(job.fit.supported.slice(0,4).join(' · '))}</dd></div>` : ''}${job.compensation?.pay?.length ? `<div><dt>Pay</dt><dd>${escape(job.compensation.pay.join(' · '))}</dd></div>` : ''}${job.fit.gaps[0] ? `<div><dt>Check first</dt><dd>${escape(job.fit.gaps[0])}</dd></div>` : ''}</dl></article>`;
}

function renderDeckProgress() {
  const progress = triageProgress(research.jobs, deckLane, saved, passed);
  $('#deck-progress').textContent = `${progress.reviewed} of ${progress.total} reviewed`;
  $('#deck-bar').max = Math.max(1, progress.total);
  $('#deck-bar').value = progress.reviewed;
  return progress;
}

function renderDeck(arriving = false) {
  const queue = deckQueue();
  const progress = renderDeckProgress();
  deckJob = queue[0] || null;
  $('#deck-actions').hidden = !queue.length;
  $('#deck-card').innerHTML = queue.length ? card(queue[0]) : progress.done
    ? donePanel(progress, deckLane, arriving).replace('<button class="quiet-button" data-show-passed aria-pressed="false">Show passed roles</button>', '<button class="quiet-button" data-close-deck>Back to the field</button>')
    : `<div class="caught-up"><h2>Nothing left in this view</h2><p>Every role matching the current filters has a decision. Clear the filters to review the rest of ${placeName(deckLane)}.</p><div class="caught-up-actions"><button class="quiet-button" data-close-deck>Back to the field</button></div></div>`;
  if (!queue.length) {const heading = deck.querySelector('.caught-up h2'); heading.tabIndex = -1; heading.focus({preventScroll:true}); if (arriving && progress.done) burst(deck.querySelector('.done-mark'));}
  else {fillBars($('#deck-card')); countUp(deck.querySelector('.card .score'));}
}

function openDeck(record = true) {
  if (!research || !laneOf(view)) return;
  deckLane = laneOf(view);
  renderDeck();
  if (!deck.open) deck.showModal();
  field3d?.hold?.(true);
  if (record && !deckActive) settled(() => history.pushState({view, deck:true, pushed:true}, '', routeHash(view)));
  deckActive = true;
  deck.querySelector('[data-deck="save"]')?.focus({preventScroll:true});
}

function deckDecide(decision) {
  const current = deck.querySelector('[data-card]');
  if (!current || current.classList.contains('out-pass') || current.classList.contains('out-save')) return;
  const id = current.dataset.card;
  if (!commit(id, decision)) return;
  const title = known(id)?.title || 'role';
  toast(decision === 'save' ? `Saved ${title}.` : `Passed on ${title}.`, true);
  const next = () => renderDeck(true);
  if (motion()) {current.classList.add(decision === 'save' ? 'out-save' : 'out-pass'); setTimeout(next, 250);} else next();
}

let deckActive = false;
function afterDeckClose() {
  if (!deckActive) return;
  deckActive = false; deckJob = null;
  // The last decision's Undo stays on screen for its full time.
  if (deck.contains($('#toast'))) document.body.append($('#toast'));
  leave('deck');
  field3d?.hold?.(file.open || deck.open);
  if (listStale && LIST_VIEWS.includes(view)) renderJobs();
  ($('[data-review]') || $('#heading')).focus({preventScroll:true});
}
deck.addEventListener('close', () => {if (!deck.open) afterDeckClose();});
dragCard($('#deck-card'), decision => deckDecide(decision));
function closeDeck() {if (deck.open) deck.close(); afterDeckClose();}
deck.addEventListener('cancel', event => {event.preventDefault(); closeDeck();});

/* Profile and sources */
function weightSummary() {
  const categories = research.jobs.find(job => job.fit?.categories?.length)?.fit.categories || [];
  if (!categories.length) return 'Each role is scored on responsibilities, role alignment, tools, experience, industry and location.';
  const parts = categories.map(category => `${category.name.toLowerCase()} ${category.weight}`);
  return `Out of 100 points: ${parts.slice(0, -1).join(', ')} and ${parts.at(-1)}.`;
}

function renderProfile() {
  const profile = research.profile;
  const chips = items => `<ul class="chips">${items.map(item => `<li>${escape(item)}</li>`).join('')}</ul>`;
  const weights = (research.jobs.find(job => job.fit?.categories?.length)?.fit.categories || []).map(category => `<li>${escape(category.name)} <b>${escape(category.weight)}</b></li>`).join('');
  $('#content').innerHTML = `<section class="document"><dl class="fact-list"><dt>Level</dt><dd>${escape(profile.minimumRoleLevel || 'Manager and above')}</dd><dt>Experience</dt><dd>${escape(profile.experienceYears)} years, through ${escape(new Date(`${profile.profileAsOf}-01T00:00:00Z`).toLocaleString('en-IN', {month:'long', year:'numeric', timeZone:'UTC'}))}</dd><dt>Places</dt><dd>${escape(profile.locations.join(' · '))}</dd>${profile.marketExperience ? '<dt>Markets</dt><dd>International, mostly United States</dd>' : ''}<dt>Employers</dt><dd>${escape(profile.employerPreference)}</dd><dt>Pay</dt><dd>${profile.minimumTotalCtcLpa === null ? 'No floor set' : `₹${escape(profile.minimumTotalCtcLpa)}L total CTC`}</dd></dl><h3>Strengths</h3>${chips(Object.keys(profile.responsibilities))}<h3>Tools</h3>${chips(Object.keys(profile.tools))}<h3>Score, out of 100</h3><ul class="chips weights">${weights}</ul><p class="research-date">Built only from the supplied CV. Nothing identifying is stored here, and nothing is sent to employers.</p></section>`;
}

function renderSources() {
  const count = state => research.sources.filter(source => sourceState(source.status) === state).length;
  const [read, waiting, failed] = [count('read'), count('waiting'), count('failed')];
  const careerChecks = (companyResearch?.careerChecks || []).map(check => `<li><h3>${escape(check.company)} <span>${escape(check.status)}</span></h3><p>${escape(check.note)}</p><p class="research-date">${dated(check.checkedAt)} · ${sourceLinks([{label:'Career page',url:check.url}])}</p></li>`).join('');
  const sources = [...research.sources].sort((a, b) => b.relevant - a.relevant || a.company.localeCompare(b.company));
  const stat = (number, label) => `<div><b>${escape(number)}</b><span>${label}</span></div>`;
  // Employers with a role listed, or a failed check, come first; the rest open on request.
  const shown = source => source.relevant || sourceState(source.status) === 'failed';
  const quiet = sources.filter(source => !shown(source)).length;
  const listed = [...new Set(research.jobs.filter(job => isFresh(job)).map(job => job.company))];
  const researched = !listed.length ? '' : companyResearch ? `${listed.filter(name => companyResearch.companies[name]).length}/${listed.length}` : companyState === 'loading' ? '…' : '';
  // The check column says when the feed was last read; a feed that was not read says why, never "closed".
  const check = source => {
    const state = sourceState(source.status), when = ago(source.checkedAt);
    const reason = escape(String(source.status).split(';')[0].replace(' to the next scan', ''));
    if (state === 'read') return `<td class="source-check">${ICON.yes}<span class="sr-only">Read </span>${when || 'Read'}</td>`;
    if (state === 'waiting') return `<td class="source-check source-waiting">${ICON.age}${reason}${when ? ` · read ${when}` : ''}</td>`;
    return `<td class="source-check source-problem">${ICON.check}${reason}${when ? ` · ${when}` : ''}</td>`;
  };
  $('#content').innerHTML = `<section class="document"><div class="stats paper-stats">${stat(read, read === research.sources.length ? `feeds read, ${cadence(research.observations)}` : `of ${research.sources.length} feeds read`)}${waiting ? stat(waiting, 'queued') : ''}${stat(failed, 'failed')}${stat(research.sources.reduce((sum, source) => sum + source.examined, 0).toLocaleString('en-IN'), 'postings read')}${researched ? stat(researched, 'listed employers researched') : ''}</div></section><div class="table-wrap"><table class="sources-table"><thead><tr><th scope="col">Employer</th><th scope="col">Last read</th><th scope="col">Postings</th><th scope="col">Listed</th></tr></thead><tbody>${sources.map(source => `<tr${shown(source) ? '' : ` class="quiet-source"${sourcesExpanded ? '' : ' hidden'}`}><th scope="row"><span>${logo(source.company, true)}${escape(source.company)}</span></th>${check(source)}<td>${escape(source.examined)}</td><td>${escape(source.relevant)}</td></tr>`).join('')}</tbody></table></div>${quiet && !sourcesExpanded ? `<p class="more-sources"><button type="button" class="quiet" id="all-sources">Show ${quiet} more with nothing listed</button></p>` : ''}${careerChecks ? `<section class="document"><h2>Checked by hand</h2><ul class="career-checks">${careerChecks}</ul></section>` : ''}`;
}

/* Links and Back: every view and role file has an address, and the browser's Back closes what was opened last. */
let routing = false;   // true while the address is being followed rather than written
let backing = false;   // true between history.back() and the popstate that answers it
const queued = [];
const settled = run => {if (backing) queued.push(run); else try {run();} catch {}};
function syncTitle() {document.title = pageTitle(view, file.open ? fileJob : null);}

// A dialog the visitor closed gives its history entry back. One that was landed on directly has nothing beneath it, so the address is rewritten instead.
function leave(kind) {
  if (!routing) {
    const state = history.state;
    if (kind === 'role' ? state?.role : state?.deck && !state.role) {
      if (state.pushed) {backing = true; history.back();}
      else try {history.replaceState({view}, '', routeHash(view));} catch {}
    }
  }
  syncTitle();
}

function follow(run) {
  const was = routing;
  routing = true;
  try {run();} finally {routing = was;}
}

// Back, Forward or an edited address: bring the page to what the address says.
function applyRoute() {
  const state = history.state, parsed = parseRoute(location.hash);
  if (!research) return;
  // An address without a state was typed, or is an in-page anchor such as the skip link; anything unknown is the current
  // view with nothing open. A role typed over a plain view sits on that view's entry, so closing it goes back. Typed over
  // an open file or the review, the entry beneath is not a list, so closing it rewrites the address to the list instead,
  // and Back still returns to what was open before.
  const want = state?.view ? state : parsed?.role ? {view, role:parsed.role, pushed:!file.open && !deck.open} : parsed?.view ? {view:parsed.view} : {view};
  // An address under #/ that names nothing becomes the current view's own; other fragments, such as #main, are left alone.
  if (!state?.view) try {if (!parsed && location.hash.startsWith('#/')) history.replaceState(want, '', routeHash(view)); else history.replaceState(want, '');} catch {}
  follow(() => {
    if (file.open && want.role !== fileId) closeFile();
    if (deck.open && !want.deck) closeDeck();
    if (want.view !== view) switchView(want.view, false);
    if (want.deck && !deck.open) openDeck(false);
    if (want.role && !file.open) {
      const job = jobById(want.role);
      if (job && isFresh(job)) openFile(want.role, false);
      else {toast('No longer listed'); try {history.replaceState({view}, '', routeHash(view));} catch {}}
    }
  });
  syncTitle();
}
window.addEventListener('popstate', () => {
  if (backing) {backing = false; syncTitle(); queued.splice(0).forEach(run => {try {run();} catch {}}); return;}
  applyRoute();
});

// A link straight to a role opens its file over the list it belongs to, once there is data to find it in.
let landingRole = null;
// True when the page was reloaded on a role file this session opened: its list's entry is still beneath it.
let landingPushed = false;
function resolveLanding(final) {
  if (!landingRole || !research) return;
  const job = jobById(landingRole);
  if (job && isFresh(job)) {
    const id = landingRole, home = job.lane === 'international' ? 'international' : 'jobs';
    landingRole = null;
    if (view !== home) {view = home; render();}
    follow(() => openFile(id, false));
    try {history.replaceState(landingPushed ? {view, role:id, pushed:true} : {view, role:id}, '', routeHash(view, id));} catch {}
  } else if (final) {
    landingRole = null;
    try {history.replaceState({view}, '', routeHash(view));} catch {}
    toast('No longer listed');
  }
  syncTitle();
}

function switchView(next, record = true) {
  follow(() => {closeFile(); closeDeck();});
  const leaving = view;
  if (LIST_VIEWS.includes(view)) viewFilters.set(view,{query:$('#search').value,location:$('#location').value,minimum:$('#minimum').value,sort:$('#sort').value});
  view = next;
  const filters = viewFilters.get(view) || {query:'',location:'all',minimum:'0',sort:'match'};
  $('#search').value = filters.query; $('#location').value = filters.location; $('#minimum').value = filters.minimum; $('#sort').value = filters.sort;
  entrance = true;
  const arrive = () => {
    render();
    window.scrollTo({top:0,behavior:'instant'});
    $('#heading').focus({preventScroll:true});
  };
  // Following the address draws at once, so a role file opened in the same step finds its own list on the page.
  if (record) changeView(arrive); else arrive();
  // A view change adds an entry, unless it replaces a dialog's entry or goes nowhere.
  if (record) settled(() => {
    const state = history.state;
    if (state?.role || state?.deck) history.replaceState({view}, '', routeHash(view));
    else if (leaving !== view) history.pushState({view}, '', routeHash(view));
  });
  syncTitle();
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
  if (view === 'profile') renderProfile(); else {needCompanies(); renderSources();}
  arrive();
}

/* Loading */
let loading = true;
function releaseLoader() {
  if (!loading) return;
  loading = false;
  const loader = $('#loader');
  if (loader) {loader.classList.add('done'); setTimeout(() => loader.remove(), 600);}
}
function enableControls() {
  for (const control of document.querySelectorAll('.nav, #filters input, #filters select')) control.disabled = !research;
}

// Redraws behind whatever the visitor is doing: no arrival motion, the same row under the eye, the same focus, dialogs left open.
function renderQuietly() {
  const anchor = [...document.querySelectorAll('#content .row')].find(row => row.getBoundingClientRect().bottom > 0);
  const top = anchor?.getBoundingClientRect().top, y = window.scrollY;
  const active = document.activeElement;
  const focusedRow = active?.closest?.('#content .row'), focused = focusedRow?.id;
  const nearby = focusedRow ? rowsAround(focusedRow) : [];
  const control = active?.matches?.('[data-save]') ? '[data-save]' : active?.matches?.('[data-pass], [data-restore]') ? '[data-pass], [data-restore]' : active?.matches?.('a.pass') ? 'a.pass' : '.role-open';
  // A note or status being edited keeps its focus, its text and its caret: typing must never fall through to the shortcuts.
  const editing = active?.matches?.('[data-note-for], select[data-status]') && !file.contains(active)
    ? {selector:active.dataset.noteFor !== undefined ? `[data-note-for="${CSS.escape(active.dataset.noteFor)}"]` : `select[data-status="${CSS.escape(active.dataset.status)}"]`, value:active.value, start:active.selectionStart, end:active.selectionEnd}
    : null;
  entrance = false;
  render();
  const again = anchor && document.getElementById(anchor.id);
  if (again) window.scrollBy({top:again.getBoundingClientRect().top - top, behavior:'instant'}); else window.scrollTo({top:y, behavior:'instant'});
  const field = editing && $('#content').querySelector(editing.selector);
  if (field) {
    field.value = editing.value;
    field.focus({preventScroll:true});
    if (typeof editing.start === 'number') try {field.setSelectionRange(editing.start, editing.end);} catch {}
  } else if (focused) {
    // The same control, else the row's title or its link out: never one that decides something. A row that is gone hands
    // focus to the row now in its place.
    const row = [focused, ...nearby].map(id => document.getElementById(id)).find(Boolean);
    ((row?.id === focused && row.querySelector(control)) || row?.querySelector('.role-open') || row?.querySelector('a.pass') || $('#heading')).focus({preventScroll:true});
  }
  if (file.open && fileJob) {refreshFile(); ensureReader(known(fileId));}
  // The card moves on only if its role is gone; one on its way out after a decision is replaced by that decision.
  if (deck.open && deckJob && !deck.querySelector('.card.out-save, .card.out-pass')) {
    if (deckQueue().some(job => job.id === deckJob.id)) renderDeckProgress(); else renderDeck();
  }
}

// Company research never holds up the roles: it is fetched when a role file or Sources first needs it, or once the page
// has settled and the logos have had the connection. Whatever is waiting on it is patched when it lands.
let companyRequest = null;
function needCompanies() {
  if (companyRequest) return;
  if (!companyResearch) companyState = 'loading';
  companyRequest = loadCompanies();
}
function warmCompanies() {
  if (file.open || view === 'sources') {needCompanies(); return;}
  setTimeout(() => window.requestIdleCallback ? requestIdleCallback(needCompanies) : needCompanies(), 3000);
}
async function loadCompanies() {
  try {
    const response = await fetch('data/companies.json', {cache:'no-cache'});
    if (!response.ok) throw new Error('Company research unavailable');
    const incoming = await response.json();
    if (incoming.schemaVersion !== 1 || !incoming.companies) throw new Error('Unexpected company research');
    companyResearch = incoming; companyState = 'ready';
  } catch {
    // The next role file, or Refresh, asks again.
    companyRequest = null;
    if (!companyResearch) companyState = 'failed';
  }
  const panel = document.getElementById('file-panel-company');
  if (file.open && fileJob && panel) panel.innerHTML = companyContext(fileJob);
  if (view === 'sources' && research) {const y = window.scrollY; renderSources(); window.scrollTo({top:y, behavior:'instant'});}
}

let loadingNow = false, lastLook = 0;
async function load(event, quiet = false) {
  if (loadingNow) return;
  loadingNow = true; lastLook = Date.now();
  // A disabled button loses focus, so a keyboard visitor gets it back afterwards.
  const pressed = document.activeElement === $('#reload');
  $('#reload').disabled = true;
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), 15000);
  try {
    const logoRequest = fetch('logos/index.json', {signal:controller.signal}).then(response => response.ok ? response.json() : null).catch(() => null);
    // The browser revalidates its own copy, so an unchanged file costs one short conditional request.
    const response = await fetch('data/jobs.json', {signal:controller.signal, cache:'no-cache'});
    if (!response.ok) throw new Error('Employer research could not be loaded');
    let incoming = await response.json();
    if (!drawable(incoming)) throw new Error('Unexpected research dataset');
    const index = await logoRequest;
    const nextLogos = index && typeof index === 'object' && !Array.isArray(index) ? index : logos;
    const first = !research;
    // A server that has not caught up can answer with an earlier check than the one on screen; the later one stays.
    if (!first && Date.parse(incoming.checkedAt) < Date.parse(research.checkedAt)) incoming = research;
    const newer = first || research.checkedAt !== incoming.checkedAt;
    const changed = newer || JSON.stringify(nextLogos) !== JSON.stringify(logos);
    if (!first && newer) {readerGeneration++; readerStates.clear(); clearReaderCache(); companyRequest = null;}
    const earlier = {research, logos};
    research = incoming; logos = nextLogos;
    try {
      adoptTracker();
      newRoles = new Set([...newRoles, ...newSinceLastVisit(storage, incoming.jobs.filter(job => isFresh(job)).map(job => job.id))]);
      $('#status').innerHTML = '';
      // The copy kept on this device is already on screen; redraw only when the employer check is a newer one.
      if (first) render(); else if (changed) renderQuietly();
    } catch (error) {
      // A payload that cannot be drawn is not what is on screen, and is never kept for the next visit.
      research = earlier.research; logos = earlier.logos;
      if (research) try {render();} catch {}
      throw error;
    }
    // Kept only once it has been drawn.
    if (storage) writeSnapshot(storage, research, logos);
    if (event) toast(newer ? `Updated. Checked ${stampLabel(research.checkedAt)}.` : 'Nothing new since the last check.');
    resolveLanding(true);
  } catch {
    if (!quiet) $('#status').innerHTML = research
      ? `<p class="notice error">The latest research could not be loaded, so this is the copy checked ${escape(stampLabel(research.checkedAt))}. Choose Refresh to retry.</p>`
      : '<p class="notice error">The published research could not be loaded. Check your connection and choose Refresh to retry.</p>';
    // With no radar to draw, the hero gives its room to the notice below it, so the first screen says what happened.
    if (!research) {$('#hero').classList.add('solo'); $('#content').innerHTML = ''; $('#intro').textContent = 'Research unavailable.'; $('#freshness').textContent = '';}
    // The notice sits at the top of the list, which may be off screen; whoever pressed Refresh is told where they are.
    if (event) toast(research ? `Could not refresh. Showing the copy checked ${stampLabel(research.checkedAt)}.` : 'Could not load the research. Check your connection.');
    resolveLanding(true);
  } finally {
    clearTimeout(timeout);
    loadingNow = false;
    $('#reload').disabled = false;
    if (pressed && (document.activeElement === document.body || !document.activeElement)) $('#reload').focus({preventScroll:true});
    releaseLoader();
    enableControls();
  }
  if (event) companyRequest = null;
  warmCompanies();
}

// A repeat visit draws the copy kept on this device at once, then checks for a newer one.
function start() {
  const landing = parseRoute(location.hash);
  if (landing?.view) view = landing.view;
  landingRole = landing?.role || null;
  let earlier = null;
  try {earlier = history.state;} catch {}
  landingPushed = Boolean(landingRole && earlier?.pushed && earlier.role === landingRole);
  try {if (landing) history.replaceState({view}, '', landingRole ? location.hash : routeHash(view)); else if (location.hash.startsWith('#/')) history.replaceState({view}, '', routeHash(view)); else history.replaceState({view}, '');} catch {}
  syncTitle();
  // A kept copy that cannot be drawn is thrown away; nothing here may stop the fresh load below.
  try {
    const kept = storage && readSnapshot(storage);
    if (kept && kept.research.jobs.some(job => isFresh(job))) {
      research = kept.research; logos = kept.logos;
      adoptTracker(); render(); releaseLoader(); enableControls(); resolveLanding(false);
    }
  } catch {
    research = undefined; logos = {};
    try {storage.removeItem('mr.x.snapshot');} catch {}
  }
  load();
}

/* Decisions from the list */
// Re-render the list, keeping the viewport anchored and focus on the same or the next role.
function renderInPlace(id, focusNext = false, control = '.role-open') {
  const current = document.getElementById(`role-${id}`);
  const top = current ? current.getBoundingClientRect().top : null;
  const candidates = focusNext ? rowsAround(current) : [`role-${id}`];
  renderJobs();
  focusRow(candidates, focusNext ? '.role-open' : control, top);
}

// Where to go when a row leaves the list: the ones after it, then the ones before it, nearest first.
function rowsAround(row) {
  const rows = [...document.querySelectorAll('#content .row')], index = rows.indexOf(row);
  return [...rows.slice(index + 1), ...rows.slice(0, Math.max(index, 0)).reverse()].map(item => item.id);
}

// Focus the first of these rows still on the page, or the panel that has taken the list's place.
function focusRow(ids, control = '.role-open', top = null) {
  const target = ids.map(item => document.getElementById(item)).find(Boolean);
  if (target) {
    if (top !== null) window.scrollBy({top: target.getBoundingClientRect().top - top, behavior:'instant'});
    (target.querySelector(control) || target.querySelector('.role-open, [data-save]'))?.focus({preventScroll:true});
    target.scrollIntoView({block:'nearest', behavior:'instant'});
  } else {
    const panel = document.querySelector('#content .caught-up h2, #content .empty h2');
    if (panel) {panel.tabIndex = -1; panel.focus({preventScroll:true}); panel.scrollIntoView({block:'center', behavior: motion() ? 'smooth' : 'instant'});}
  }
}

function refreshFile() {
  const job = known(fileId);
  if (!job || !file.open) return;
  // Neither block is rewritten while it holds focus: a field being typed in, or a button about to be pressed, stays put.
  const [actions, track] = [file.querySelector('.file-actions'), file.querySelector('.file-track')];
  if (!track.contains(document.activeElement)) track.innerHTML = trackControls(job.id);
  if (!actions.contains(document.activeElement)) actions.innerHTML = fileActions(job);
  else {
    const held = document.activeElement.matches('[data-save]') ? '[data-save]' : document.activeElement.matches('[data-pass], [data-restore]') ? '[data-pass], [data-restore]' : '.apply';
    actions.innerHTML = fileActions(job);
    actions.querySelector(held)?.focus({preventScroll:true});
  }
}

async function copySaved() {
  const ids = [...document.querySelectorAll('#content .row')].map(item => item.id.replace(/^role-/, '')).filter(id => tracker[id]);
  const text = copyList(tracker, ids);
  try {
    await navigator.clipboard.writeText(text);
    toast(`Copied ${ids.length} to the clipboard.`);
  } catch {
    toast('This browser did not allow copying.');
  }
}

function pass(id) {
  const title = known(id)?.title;
  if (!title || !commit(id, 'pass')) return;
  if (file.open) {
    const next = rowsAround(document.getElementById(`role-${id}`));
    closeFile();
    // Over the review the next card takes over; over the list, focus carries on from the row after the one passed.
    if (!deck.open) focusRow(next);
    toast(`Passed on ${title}.`, true);
    return;
  }
  const current = document.getElementById(`role-${id}`);
  const finish = () => {renderInPlace(id, true); toast(`Passed on ${title}.`, true);};
  if (current && motion() && !showPassed) foldAway(current, finish); else finish();
}

function restore(id) {
  if (!commit(id, 'clear')) return;
  if (file.open) {refreshFile(); file.querySelector('[data-pass]')?.focus();} else renderInPlace(id, false, '[data-pass]');
  toast(`${known(id).title} is back in the list.`, true);
}

function toggleSave(id) {
  if (!id) return;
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
  // Only this role's record goes back, in its old place; statuses and notes changed on others since then stay.
  const records = {...untrack(tracker, id), ...(before.record ? {[id]:before.record} : {})};
  const restored = Object.fromEntries([...before.order, ...Object.keys(records)].filter(key => records[key]).map(key => [key, records[key]]));
  if (!persist({saved:before.saved, passed:before.passed, tracker:restored})) return;
  if (file.open) refreshFile();
  else if (deck.open) {renderDeck(); deck.querySelector('[data-deck="save"]')?.focus({preventScroll:true});}
  else if (LIST_VIEWS.includes(view)) {
    renderJobs();
    const current = document.getElementById(`role-${id}`);
    if (current) {current.scrollIntoView({block:'center', behavior:'instant'}); current.querySelector('.role-open, [data-save]')?.focus({preventScroll:true});}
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
    const tabIndex = FILE_TABS.findIndex(([name]) => name === fileTab);
    if (/^[1-4]$/.test(key)) {event.preventDefault(); showFileTab(FILE_TABS[Number(key) - 1][0]);}
    if (event.target.closest?.('[role="tab"]') && (event.key === 'ArrowRight' || event.key === 'ArrowLeft')) {event.preventDefault(); showFileTab(FILE_TABS[(tabIndex + (event.key === 'ArrowRight' ? 1 : FILE_TABS.length - 1)) % FILE_TABS.length][0], true);}
    if (key === 'j' || key === 'k') {event.preventDefault(); stepFile(key === 'j' ? 1 : -1);}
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

// A tab left open catches up when it is looked at again: the age of the check at once, newer data at most every ten
// minutes. A look that fails says nothing, because the page is as right as it was.
document.addEventListener('visibilitychange', () => {
  if (document.visibilityState !== 'visible' || !research) return;
  renderFreshness();
  if (Date.now() - lastLook >= 10 * 60000) load(null, true);
});
// A tab that stays in view does the same by the clock: the age every minute, newer data every half hour.
setInterval(() => {
  if (document.visibilityState !== 'visible' || !research) return;
  renderFreshness();
  if (Date.now() - lastLook >= 30 * 60000) load(null, true);
}, 60000);

// A press and release beside the role file closes it. Selecting text that ends out there does not.
let pressedBeside = false;
const beside = event => {
  if (event.target !== file) return false;
  const box = file.getBoundingClientRect();
  return event.clientX < box.left || event.clientX > box.right || event.clientY < box.top || event.clientY > box.bottom;
};
document.addEventListener('pointerdown', event => {pressedBeside = beside(event);});

document.addEventListener('click', event => {
  if (pressedBeside && beside(event)) {closeFile(); return;}
  const button = event.target.closest('button');
  if (!button) return;
  const data = button.dataset;
  if (data.view) switchView(data.view);
  if ('reset' in data) {$('#search').value = ''; $('#minimum').value = '0'; $('#location').value = 'all'; $('#sort').value = 'match'; showPassed = false; if (view === 'saved' && !Object.keys(tracker).length) switchView('jobs'); else render();}
  if ('reload' in data) load(event);
  if ('copyList' in data) copySaved();
  if (data.fileStep) stepFile(Number(data.fileStep), true);
  if ('undo' in data) undo();
  if (button.id === 'all-sources') {sourcesExpanded = true; document.querySelectorAll('.quiet-source').forEach(row => {row.hidden = false;}); button.parentElement.remove(); const first = document.querySelector('.quiet-source th'); if (first) {first.tabIndex = -1; first.focus({preventScroll:true});}}
  if ('review' in data) openDeck();
  if ('closeDeck' in data) closeDeck();
  if ('closeFile' in data) closeFile();
  if (data.fileTab) showFileTab(data.fileTab);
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

// Status and note are kept as they change. Nothing is redrawn under the field being typed in.
document.addEventListener('change', event => {
  const id = event.target.dataset?.status;
  if (!id) return;
  // A status that could not be kept is not shown as if it had been.
  if (!keepTracker(setStatus(tracker, id, event.target.value))) {if (tracker[id]) event.target.value = tracker[id].status; return;}
  for (const other of document.querySelectorAll(`select[data-status="${CSS.escape(id)}"]`)) other.value = tracker[id].status;
  if (view === 'saved') $('#intro').innerHTML = savedIntro();
});
document.addEventListener('input', event => {
  const id = event.target.dataset?.noteFor;
  if (id) keepTracker(setNote(tracker, id, event.target.value));
});

/* Field interactions: a pointer convenience; the list below carries the same roles for keyboards and screen readers. */
const tip = $('#map-tip');
const field3d = createField($('#map'), {
  onOpen:id => openFile(id),
  onHover:info => {
    const job = info && jobById(info.id);
    if (!job) {tip.hidden = true; return;}
    tip.innerHTML = `<strong>${escape(job.title)}</strong><span>${escape(job.company)} · ${escape(job.fit.total)}% match${saved[job.id] ? ' · saved' : passed[job.id] ? ' · passed' : ''}</span>`;
    tip.style.left = `${info.x}px`; tip.style.top = `${info.y}px`;
    tip.hidden = false;
  },
});
// Pointing at a role in the list lights its mark on the field.
$('#content').addEventListener('pointerover', event => {const row = event.target.closest('.row[data-job-id]'); if (row && !row.contains(event.relatedTarget)) field3d.light(row.dataset.jobId);});
$('#content').addEventListener('pointerout', event => {const row = event.target.closest('.row[data-job-id]'); if (row && !row.contains(event.relatedTarget)) field3d.light(null);});
window.addEventListener('resize', () => placeMarker($('nav')));

// The headline takes focus when there is no better place for it, from the first visit on.
$('#heading').tabIndex = -1;
$('.brand').addEventListener('click', event => {event.preventDefault(); if (research) switchView('jobs');});
$('#reload').addEventListener('click', load);
$('#shortcuts-toggle').addEventListener('click', () => toggleShortcuts());
$('#search').addEventListener('input', renderJobs);
for (const id of ['#location','#minimum','#sort']) $(id).addEventListener('change', renderJobs);
start();
