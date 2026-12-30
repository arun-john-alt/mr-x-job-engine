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
export const FIELD = {size:600, inner:74, outer:232, node:16, smallest:4, start:-120};

export function sectorOf(title) {
  const index = SECTORS.findIndex(sector => sector.test.test(title));
  // A title nothing matches, even an empty one, still gets a place.
  return index < 0 ? SECTORS.length - 1 : index;
}

export function radiusFor(fit, field = FIELD) {
  const share = Math.min(1, Math.max(0, (100 - fit) / 65));
  return field.inner + share * (field.outer - field.inner);
}

// How far a mark may stand from the distance its match earns, to make room for its neighbours.
const REACH = 34;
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
      // Alternate around the wedge's centre line so the strongest roles sit in the middle. A crowded field cannot afford
      // that (equal matches would all start side by side), so there the roles start spread over the whole wedge.
      const step = field.crowded ? (order * 0.6180339887 % 1) * 2 - 1 : (order % 2 ? 1 : -1) * Math.ceil(order / 2) / Math.max(1, Math.ceil(members.length / 2));
      const {from, to} = spans[index];
      const angle = (from + to) / 2 + step * Math.max(0, (to - from) / 2 - 9);
      nodes.push({id:job.id, sector:index, target, from, to,
        x:centre + target * Math.cos(rad(angle)), y:centre + target * Math.sin(rad(angle))});
    });
  });
  for (let pass = 0; pass < 160; pass++) {
    let moved = false;
    for (let i = 0; i < nodes.length; i++) for (let j = i + 1; j < nodes.length; j++) {
      const a = nodes[i], b = nodes[j];
      let dx = b.x - a.x, dy = b.y - a.y, distance = Math.hypot(dx, dy);
      if (distance >= gap) continue;
      moved = true;
      if (distance < 0.01) {dx = Math.cos(i + j); dy = Math.sin(i + j); distance = 1;}
      const push = (gap - distance) / 2;
      a.x -= dx / distance * push; a.y -= dy / distance * push;
      b.x += dx / distance * push; b.y += dy / distance * push;
    }
    // Everyone has room and is where it belongs: more passes would change nothing.
    if (!moved && pass) break;
    for (const node of nodes) {
      let radius = Math.hypot(node.x - centre, node.y - centre) || 1;
      let angle = Math.atan2(node.y - centre, node.x - centre) * 180 / Math.PI;
      // Measured from the middle of the wedge: one wider than half a turn would otherwise throw its far side onto its edge.
      const middle = (node.from + node.to) / 2;
      while (angle < middle - 180) angle += 360;
      while (angle > middle + 180) angle -= 360;
      radius = Math.min(Math.min(field.outer, node.target + REACH), Math.max(Math.max(field.inner, node.target - REACH), radius));
      const margin = Math.asin(Math.min(1, (field.node + 1) / radius)) * 180 / Math.PI;
      angle = Math.min(node.to - margin, Math.max(node.from + margin, angle));
      node.x = centre + radius * Math.cos(rad(angle)); node.y = centre + radius * Math.sin(rad(angle));
    }
  }
  return nodes.map(({id, sector, x, y}) => ({id, sector, x:Math.round(x * 10) / 10, y:Math.round(y * 10) / 10}));
}

export function closestPair(nodes) {
  let closest = Infinity;
  for (let i = 0; i < nodes.length; i++) for (let j = i + 1; j < nodes.length; j++) closest = Math.min(closest, Math.hypot(nodes[i].x - nodes[j].x, nodes[i].y - nodes[j].y));
  return closest;
}

// The placement the page draws: the places, and the mark radius to draw them at. Marks are spaced as widely as the ring
// allows, a step closer at a time until no two touch, so a crowded field gets smaller marks instead of a pile. Past 90
// they are also drawn smaller than their spacing, because the tilted disc brings rows closer than they are placed.
export function arrange(jobs, field = FIELD) {
  const count = jobs.length, size = count > 44 ? 12 : count > 30 ? 14 : field.node;
  const drawn = node => Math.min(node, count > 160 ? 8 : count > 90 ? 10 : size);
  const roomy = layout(jobs, {...field, node:size});
  if (closestPair(roomy) >= size * 2) return {node:drawn(size), nodes:roomy};
  // The ring has a fixed area, so start from the largest size that could fill it rather than trying every one above.
  const area = Math.PI * (field.outer ** 2 - field.inner ** 2);
  const most = Math.floor((Math.sqrt(area / count) - 3) / 2);
  for (let node = Math.max(field.smallest, Math.min(size, most));; node--) {
    const nodes = layout(jobs, {...field, node, crowded:true});
    if (node <= field.smallest || closestPair(nodes) >= node * 2) return {node:drawn(node), nodes};
  }
}
