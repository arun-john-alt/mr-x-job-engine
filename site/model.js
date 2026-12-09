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
    storage?.setItem('mr.x.seen', JSON.stringify([...new Set([...(previous || []), ...ids])].slice(-2000)));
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
