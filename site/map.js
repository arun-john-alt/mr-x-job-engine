// Places each role on the field: distance from the centre follows the evidence match,
// the wedge follows the specialism named in the title. Pure and deterministic.
export const SECTORS = [
  {key:'performance', label:'Performance', test:/performance|paid|\bppc\b|\bsem\b|acquisition|digital/i},
  {key:'demand', label:'Demand', test:/demand|lifecycle|e-?mail|\bcrm\b|\babm\b/i},
  {key:'organic', label:'Organic', test:/\bseo\b|organic|content|social/i},
  {key:'product', label:'Product & field', test:/product|field|partner|brand|community|creative|operations|regional|quantitative/i},
  {key:'growth', label:'Growth', test:/growth|\bplg\b/i},
  {key:'general', label:'General', test:/./},
];
export const FIELD = {size:600, inner:74, outer:232, node:16, start:-120};

export function sectorOf(title) {
  return SECTORS.findIndex(sector => sector.test.test(title));
}

export function radiusFor(fit, field = FIELD) {
  const share = Math.min(1, Math.max(0, (100 - fit) / 65));
  return field.inner + share * (field.outer - field.inner);
}

const rad = degrees => degrees * Math.PI / 180;

// Wedges widen with the number of roles they hold, so a busy specialism does not pile up.
export function wedges(jobs, field = FIELD) {
  const counts = SECTORS.map((_, index) => jobs.filter(job => sectorOf(job.title) === index).length);
  const weights = counts.map(count => 1.6 + count);
  const total = weights.reduce((sum, weight) => sum + weight, 0);
  let from = field.start;
  return weights.map(weight => {
    const wedge = {from, to:from + 360 * weight / total};
    from = wedge.to;
    return wedge;
  });
}

export function layout(jobs, field = FIELD) {
  const centre = field.size / 2, gap = field.node * 2 + 3, spans = wedges(jobs, field);
  const nodes = [];
  SECTORS.forEach((sector, index) => {
    const members = jobs.filter(job => sectorOf(job.title) === index).sort((a, b) => b.fit - a.fit || a.id.localeCompare(b.id));
    members.forEach((job, order) => {
      const target = radiusFor(job.fit, field);
      // Alternate around the wedge's centre line so the strongest roles sit in the middle.
      const step = (order % 2 ? 1 : -1) * Math.ceil(order / 2) / Math.max(1, Math.ceil(members.length / 2));
      const {from, to} = spans[index];
      const angle = (from + to) / 2 + step * Math.max(0, (to - from) / 2 - 9);
      nodes.push({id:job.id, sector:index, target, from, to,
        x:centre + target * Math.cos(rad(angle)), y:centre + target * Math.sin(rad(angle))});
    });
  });
  for (let pass = 0; pass < 160; pass++) {
    for (let i = 0; i < nodes.length; i++) for (let j = i + 1; j < nodes.length; j++) {
      const a = nodes[i], b = nodes[j];
      let dx = b.x - a.x, dy = b.y - a.y, distance = Math.hypot(dx, dy);
      if (distance >= gap) continue;
      if (distance < 0.01) {dx = Math.cos(i + j); dy = Math.sin(i + j); distance = 1;}
      const push = (gap - distance) / 2;
      a.x -= dx / distance * push; a.y -= dy / distance * push;
      b.x += dx / distance * push; b.y += dy / distance * push;
    }
    for (const node of nodes) {
      let radius = Math.hypot(node.x - centre, node.y - centre) || 1;
      let angle = Math.atan2(node.y - centre, node.x - centre) * 180 / Math.PI;
      while (angle < node.from - 180) angle += 360;
      while (angle > node.from + 180) angle -= 360;
      radius = Math.min(Math.min(field.outer, node.target + 34), Math.max(Math.max(field.inner, node.target - 34), radius));
      const margin = Math.asin(Math.min(1, (field.node + 1) / radius)) * 180 / Math.PI;
      angle = Math.min(node.to - margin, Math.max(node.from + margin, angle));
      node.x = centre + radius * Math.cos(rad(angle)); node.y = centre + radius * Math.sin(rad(angle));
    }
  }
  return nodes.map(({id, sector, x, y}) => ({id, sector, x:Math.round(x * 10) / 10, y:Math.round(y * 10) / 10}));
}
