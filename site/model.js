export function isFresh(job, now = new Date()) {
  const age = now.getTime() - Date.parse(job.lastConfirmedOpenAt);
  return Number.isFinite(age) && age >= 0 && age < 48 * 3600 * 1000;
}

export function visibleJobs(jobs, filters, saved, now = new Date()) {
  return jobs.filter(job => {
    if (!isFresh(job, now)) return false;
    if (filters.lane && (job.lane || 'primary') !== filters.lane) return false;
    if (filters.savedOnly && !saved[job.id]) return false;
    if (filters.location === 'chennai' && !/chennai/i.test(job.location)) return false;
    if (filters.location === 'bengaluru' && !/bengaluru|bangalore/i.test(job.location)) return false;
    if (filters.location === 'remote' && !/remote/i.test(job.location)) return false;
    if (job.fit.total < filters.minimum) return false;
    return `${job.company} ${job.title} ${job.location} ${job.fit.supported.join(' ')}`.toLowerCase().includes(filters.query.trim().toLowerCase());
  }).sort((a, b) => b.fit.total - a.fit.total || a.company.localeCompare(b.company));
}

export function loadSaved(storage) {
  try {
    const saved = JSON.parse(storage.getItem('mr.x.saved') || '{}');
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

export function groupJobs(jobs) {
  const groups = new Map();
  for (const job of jobs) {
    if (!groups.has(job.company)) groups.set(job.company, {company:job.company,jobs:[]});
    groups.get(job.company).jobs.push(job);
  }
  return [...groups.values()].map(group => ({...group,jobs:group.jobs.sort((a,b)=>b.fit.total-a.fit.total || a.title.localeCompare(b.title))}))
    .sort((a,b)=>b.jobs[0].fit.total-a.jobs[0].fit.total || a.company.localeCompare(b.company));
}

export function availabilityNotice(job, unavailable = false) {
  if (unavailable) return 'Missing from the current employer feed. Availability needs confirmation; this does not establish closure.';
  if (job.refreshState?.startsWith('Not returned')) return 'Not returned in the latest scan. Availability needs confirmation; the last successful check is retained for up to 48 hours.';
  return '';
}
