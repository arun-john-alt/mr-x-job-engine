export function isFresh(job, now = new Date()) {
  const age = now.getTime() - Date.parse(job.lastConfirmedOpenAt);
  return Number.isFinite(age) && age >= 0 && age < 48 * 3600 * 1000;
}

export function visibleJobs(jobs, filters, saved, now = new Date()) {
  return jobs.filter(job => {
    if (!isFresh(job, now)) return false;
    if (filters.lane && (job.lane || 'primary') !== filters.lane) return false;
    if (filters.savedOnly && !saved[job.id]) return false;
    if (!filters.savedOnly && filters.passed?.[job.id] && !filters.showPassed) return false;
    if (filters.location === 'chennai' && !/chennai/i.test(job.location)) return false;
    if (filters.location === 'bengaluru' && !/bengaluru|bangalore/i.test(job.location)) return false;
    if (filters.location === 'remote' && !/remote/i.test(job.location)) return false;
    if (job.fit.total < filters.minimum) return false;
    return `${job.company} ${job.title} ${job.location} ${job.fit.supported.join(' ')}`.toLowerCase().includes(filters.query.trim().toLowerCase());
  }).sort(compareJobs(filters.sort));
}

export function postedTime(job) {
  const time = /^\d{4}-\d{2}-\d{2}/.test(job.publishedAt || '') ? Date.parse(job.publishedAt.slice(0, 10) + 'T00:00:00Z') : NaN;
  return Number.isFinite(time) ? time : null;
}

export function postedLabel(job, now = new Date()) {
  const time = postedTime(job);
  if (time === null) return 'Posting date not published';
  const days = Math.max(0, Math.floor((now.getTime() - time) / 86400000));
  if (days === 0) return 'Posted today';
  if (days === 1) return 'Posted yesterday';
  if (days < 60) return `Posted ${days} days ago`;
  return `Posted ${Math.round(days / 30)} months ago; confirm it is still being filled`;
}

// 'newest' orders by employer posting date; undated roles follow dated ones, then best match.
export function compareJobs(sort = 'match') {
  return (a, b) => {
    if (sort === 'newest') {
      const [left, right] = [postedTime(a), postedTime(b)];
      if (left !== right) {
        if (left === null) return 1;
        if (right === null) return -1;
        return right - left;
      }
    }
    return b.fit.total - a.fit.total || a.company.localeCompare(b.company) || a.title.localeCompare(b.title);
  };
}

// Roles first seen on this device since the previous visit. A first visit marks nothing as new.
export function newSinceLastVisit(storage, ids) {
  let previous = null;
  try {
    const stored = JSON.parse(storage?.getItem('mr.x.seen') || 'null');
    if (Array.isArray(stored)) previous = new Set(stored);
  } catch {}
  try {
    // Listed roles go last, so the cap only ever forgets roles that are no longer listed.
    const current = new Set(ids);
    storage?.setItem('mr.x.seen', JSON.stringify([...[...(previous || [])].filter(id => !current.has(id)), ...current].slice(-2000)));
  } catch {}
  return new Set(previous ? ids.filter(id => !previous.has(id)) : []);
}

export function loadSaved(storage, key = 'mr.x.saved') {
  try {
    const saved = JSON.parse(storage.getItem(key) || '{}');
    return saved && typeof saved === 'object' && !Array.isArray(saved) ? saved : {};
  } catch {
    return {};
  }
}

// A saved list that is missing or cannot be read is not an empty one: the records, which carry everything needed, stand
// in for it. On a first visit there are no records either, so nothing is saved.
export function recoverSaved(storage, tracker = {}) {
  let raw = null;
  try {raw = storage.getItem('mr.x.saved');} catch {return {};}
  try {
    const saved = raw === null ? null : JSON.parse(raw);
    if (saved && typeof saved === 'object' && !Array.isArray(saved)) return saved;
  } catch {}
  return Object.fromEntries(Object.keys(tracker).map(id => [id, true]));
}

export function reliability(observations, now = new Date()) {
  const days = new Set(observations.filter(sample => {
    const age = now - new Date(sample.checkedAt);
    return age >= 0 && age < 7 * 86400 * 1000;
  }).map(sample => new Date(sample.checkedAt).toLocaleDateString('en-CA', {timeZone: 'Asia/Kolkata'})));
  return {days: days.size, required: 7};
}

export function groupJobs(jobs, sort = 'match') {
  const groups = new Map();
  for (const job of jobs) {
    if (!groups.has(job.company)) groups.set(job.company, {company:job.company,jobs:[]});
    groups.get(job.company).jobs.push(job);
  }
  const compare = compareJobs(sort);
  return [...groups.values()].map(group => ({...group,jobs:group.jobs.sort(compare)}))
    .sort((a,b)=>compare(a.jobs[0],b.jobs[0]) || a.company.localeCompare(b.company));
}

export function availabilityNotice(job, unavailable = false) {
  if (unavailable) return 'Missing from the current employer feed. Availability needs confirmation; this does not establish closure.';
  if (job.refreshState?.startsWith('Not returned')) return 'Not returned in the latest scan. Availability needs confirmation; the last successful check is retained for up to 48 hours.';
  return '';
}

export function loadPassed(storage) {
  return storage ? loadSaved(storage, 'mr.x.passed') : {};
}

// Triage progress for one collection: every fresh role in the lane counts, whatever the current search.
export function triageProgress(jobs, lane, saved, passed, now = new Date()) {
  const pool = jobs.filter(job => isFresh(job, now) && (!lane || (job.lane || 'primary') === lane));
  const kept = pool.filter(job => saved[job.id]).length;
  const skipped = pool.filter(job => !saved[job.id] && passed[job.id]).length;
  return {total: pool.length, kept, skipped, reviewed: kept + skipped, done: pool.length > 0 && kept + skipped === pool.length};
}

// A saved and a passed decision exclude each other.
export function decide(saved, passed, id, decision) {
  const nextSaved = {...saved}, nextPassed = {...passed};
  delete nextSaved[id]; delete nextPassed[id];
  if (decision === 'save') nextSaved[id] = true;
  if (decision === 'pass') nextPassed[id] = new Date().toISOString();
  return {saved: nextSaved, passed: nextPassed};
}

/* Employer feeds */
// 'read' is a feed read to the end; 'waiting' is queued and not attempted yet (neither read nor failed); anything else failed.
export function sourceState(status) {
  const text = String(status || '');
  if (text === 'Complete' || text === 'Search complete') return 'read';
  if (/^Queued\b/.test(text)) return 'waiting';
  return 'failed';
}

// "12m ago", "2h ago", "3d ago"; empty when the time is missing, unreadable or in the future.
export function ago(stamp, now = new Date()) {
  const age = stamp ? now.getTime() - Date.parse(stamp) : NaN;
  if (!Number.isFinite(age) || age < 0) return '';
  const minutes = Math.floor(age / 60000);
  if (minutes < 1) return 'just now';
  if (minutes < 60) return `${minutes}m ago`;
  if (minutes < 48 * 60) return `${Math.floor(minutes / 60)}h ago`;
  return `${Math.floor(minutes / 1440)}d ago`;
}

/* How old the published employer check is. The schedule is best effort, so the page says so itself: 'late' once the
   check is half a day old, 'expired' once nothing it confirmed can still be inside the 48-hour window. */
export function staleness(checkedAt, now = new Date()) {
  const age = now.getTime() - Date.parse(checkedAt);
  if (!Number.isFinite(age) || age < 0) return {level:'unknown', label:''};
  return {level: age >= 48 * 3600000 ? 'expired' : age >= 12 * 3600000 ? 'late' : 'current', label:ago(checkedAt, now)};
}

/* The cadence the data itself shows: the median hours between the checks of the last seven days, or null with too few to say. */
export function typicalInterval(observations, now = new Date()) {
  const times = (Array.isArray(observations) ? observations : []).map(sample => Date.parse(sample?.checkedAt))
    .filter(time => Number.isFinite(time) && now.getTime() - time >= 0 && now.getTime() - time < 7 * 86400000).sort((a, b) => a - b);
  const gaps = times.slice(1).map((time, index) => time - times[index]).sort((a, b) => a - b);
  if (gaps.length < 5) return null;
  const middle = gaps.length >> 1;
  return (gaps.length % 2 ? gaps[middle] : (gaps[middle - 1] + gaps[middle]) / 2) / 3600000;
}

// "about every 4 hours", in whole hours; "several times a day" when the data cannot say.
export function cadence(observations, now = new Date()) {
  const hours = typicalInterval(observations, now);
  if (hours === null) return 'several times a day';
  return Math.round(hours) <= 1 ? 'about every hour' : `about every ${Math.round(hours)} hours`;
}

const DAY = /^\d{4}-\d{2}-\d{2}$/;
// A calendar date with no time of day, as hand-written research is dated.
export const dayOnly = stamp => typeof stamp === 'string' && DAY.test(stamp);
const utcDay = text => {
  const day = new Date(`${text}T00:00:00Z`);
  // A date that does not exist (31 February) must not roll over into the next month.
  return !Number.isNaN(day.getTime()) && day.toISOString().slice(0, 10) === text ? day : null;
};

/* How a stamp reads on the page. A timestamp shows its India time. A day-only date has no clock time to
   convert, so it shows the day alone, with the year once that is no longer this year. */
export function stampLabel(stamp, now = new Date()) {
  if (!dayOnly(stamp)) return `${new Date(stamp).toLocaleString('en-IN', {timeZone:'Asia/Kolkata',day:'numeric',month:'short',hour:'numeric',minute:'2-digit'})} IST`;
  const day = utcDay(stamp);
  if (!day) return stamp;
  return day.toLocaleDateString('en-IN', {timeZone:'UTC', day:'numeric', month:'short', ...(day.getUTCFullYear() === now.getUTCFullYear() ? {} : {year:'numeric'})});
}

/* News counts as recent for a set number of days after its own date, the rule scripts/research_gaps.py
   reports on. An item without a full date cannot be placed in the window, so it is left out. */
export function recentNews(news, windowDays = 90, now = new Date()) {
  const today = Date.UTC(now.getUTCFullYear(), now.getUTCMonth(), now.getUTCDate());
  return (Array.isArray(news) ? news : []).filter(item => {
    const day = utcDay(String(item?.date ?? '').slice(0, 10));
    return day !== null && (today - day.getTime()) / 86400000 <= windowDays;
  });
}

/* The last payload shown on this device, so a repeat visit can draw before the network answers. */
const SNAPSHOT = 'mr.x.snapshot';
// A payload the page can draw: every role and feed has the fields the views read without checking.
export function drawable(research) {
  const plain = value => Boolean(value) && typeof value === 'object' && !Array.isArray(value);
  const strings = (...values) => values.every(value => typeof value === 'string');
  return plain(research) && research.candidate === 'mr.x' && typeof research.checkedAt === 'string' && Number.isFinite(Date.parse(research.checkedAt))
    && plain(research.profile) && Array.isArray(research.profile.locations) && plain(research.profile.responsibilities) && plain(research.profile.tools) && Array.isArray(research.jobs) && Array.isArray(research.sources)
    && research.jobs.every(job => plain(job) && strings(job.id, job.title, job.company, job.location, job.url) && plain(job.fit) && Number.isFinite(job.fit.total)
      && Array.isArray(job.fit.supported) && Array.isArray(job.fit.gaps) && Array.isArray(job.fit.categories) && job.fit.categories.every(category => plain(category) && Number.isFinite(category.weight) && Number.isFinite(category.points)))
    && research.sources.every(source => plain(source) && strings(source.company, source.status));
}

export function readSnapshot(storage) {
  try {
    const stored = JSON.parse(storage.getItem(SNAPSHOT) || 'null');
    const research = stored?.research;
    if (stored?.v !== 1 || !drawable(research)) return null;
    const logos = stored.logos && typeof stored.logos === 'object' && !Array.isArray(stored.logos) ? stored.logos : {};
    return {research, logos};
  } catch {
    return null;
  }
}

export function writeSnapshot(storage, research, logos = {}, limit = 1_500_000) {
  try {
    const text = JSON.stringify({v:1, research, logos});
    if (text.length > limit) {storage.removeItem(SNAPSHOT); return false;}
    storage.setItem(SNAPSHOT, text);
    return true;
  } catch {
    return false;
  }
}

/* Saved roles keep their own record, so one that leaves the feed is still on the shortlist. */
export const STATUSES = ['Saved', 'Applied', 'Interviewing', 'Offer', 'Closed'];
const text = (value, length) => typeof value === 'string' ? value.replace(/\s+/g, ' ').trim().slice(0, length) : '';

export function safeUrl(value) {
  try {
    const url = new URL(value);
    return url.protocol === 'https:' && !url.username && !url.password ? url.href : '';
  } catch {
    return '';
  }
}

export function snapshotOf(job) {
  return {title:text(job.title, 200), company:text(job.company, 120), location:text(job.location, 200), url:safeUrl(job.url), fit:Number(job.fit?.total) || 0, lane:job.lane === 'international' ? 'international' : 'primary'};
}

// Anything read back from storage is checked field by field; a damaged record is dropped, never trusted.
export function loadTracker(storage) {
  let stored;
  try {stored = JSON.parse(storage.getItem('mr.x.tracker') || '{}');} catch {return {};}
  if (!stored || typeof stored !== 'object' || Array.isArray(stored)) return {};
  const tracker = {};
  for (const [id, record] of Object.entries(stored)) {
    const snapshot = record?.snapshot;
    if (!snapshot || typeof snapshot !== 'object' || !text(snapshot.title, 200) || !text(snapshot.company, 120)) continue;
    tracker[id] = {
      savedAt:Number.isFinite(Date.parse(record.savedAt)) ? record.savedAt : null,
      status:STATUSES.includes(record.status) ? record.status : 'Saved',
      note:text(record.note, 160),
      lastSeenAt:Number.isFinite(Date.parse(record.lastSeenAt)) ? record.lastSeenAt : null,
      snapshot:{title:text(snapshot.title, 200), company:text(snapshot.company, 120), location:text(snapshot.location, 200), url:safeUrl(snapshot.url), fit:Number(snapshot.fit) || 0, lane:snapshot.lane === 'international' ? 'international' : 'primary'},
    };
  }
  return tracker;
}

export function track(tracker, job, now = new Date()) {
  const earlier = tracker[job.id];
  return {...tracker, [job.id]:{savedAt:earlier?.savedAt || now.toISOString(), status:earlier?.status || 'Saved', note:earlier?.note || '', lastSeenAt:job.lastConfirmedOpenAt || earlier?.lastSeenAt || null, snapshot:snapshotOf(job)}};
}

export function untrack(tracker, id) {
  const next = {...tracker};
  delete next[id];
  return next;
}

// Brings the records in line with the saved ids and the data: ids saved before records existed gain one from any
// role still in the data (fresh or not), listed roles refresh their snapshot and last-seen time, and a record whose
// role is no longer saved goes.
export function syncTracker(tracker, saved, jobs, now = new Date()) {
  const next = {};
  const known = new Map(jobs.map(job => [job.id, job]));
  for (const id of Object.keys(saved)) {
    const job = known.get(id);
    if (job && (isFresh(job, now) || !tracker[id])) next[id] = track(tracker, job, now)[id];
    else if (tracker[id]) next[id] = tracker[id];
  }
  return next;
}

// Saved roles that the fresh data no longer lists, most recently seen first. Not listed is not closed.
export function unlisted(tracker, jobs, now = new Date()) {
  const listed = new Set(jobs.filter(job => isFresh(job, now)).map(job => job.id));
  return Object.entries(tracker).filter(([id]) => !listed.has(id)).map(([id, record]) => ({id, ...record}))
    .sort((a, b) => (Date.parse(b.lastSeenAt) || 0) - (Date.parse(a.lastSeenAt) || 0) || a.snapshot.title.localeCompare(b.snapshot.title));
}

export function statusCounts(tracker) {
  const counts = Object.fromEntries(STATUSES.map(status => [status, 0]));
  for (const record of Object.values(tracker)) counts[STATUSES.includes(record.status) ? record.status : 'Saved']++;
  return counts;
}

export function setStatus(tracker, id, status) {
  return tracker[id] && STATUSES.includes(status) ? {...tracker, [id]:{...tracker[id], status}} : tracker;
}

export function setNote(tracker, id, note) {
  return tracker[id] ? {...tracker, [id]:{...tracker[id], note:text(note, 160)}} : tracker;
}

// One line per role, in the order given: title, company, status, link.
export function copyList(tracker, ids = Object.keys(tracker)) {
  return ids.filter(id => tracker[id]).map(id => {
    const {snapshot, status} = tracker[id];
    return [snapshot.title, snapshot.company, status, snapshot.url].filter(Boolean).join(' · ');
  }).join('\n');
}

/* Links: every view and role file has an address. */
const ROUTES = {jobs:'', international:'global', saved:'saved', profile:'profile', sources:'sources'};
export function parseRoute(hash) {
  const path = String(hash || '').replace(/^#/, '');
  if (!path.startsWith('/')) return null;
  const [head, id, ...rest] = path.slice(1).split('/');
  if (head === 'role') {
    try {return id && !rest.length ? {role:decodeURIComponent(id)} : null;} catch {return null;}
  }
  const view = Object.keys(ROUTES).find(name => ROUTES[name] === head);
  return view && id === undefined ? {view} : null;
}

export function routeHash(view, role = null) {
  if (role) return `#/role/${encodeURIComponent(role)}`;
  return `#/${ROUTES[view] ?? ''}`;
}

export function pageTitle(view, job = null) {
  if (job) return `mr.x · ${job.title} at ${job.company}`;
  return `mr.x · ${{jobs:'Discover', international:'Global remote', saved:'Saved', profile:'Profile', sources:'Sources'}[view] || 'Discover'}`;
}
