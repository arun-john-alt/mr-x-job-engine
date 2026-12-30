// The field in three dimensions: a tilted disc that keeps turning, a beam that keeps sweeping,
// and every role standing on it as a logo on a stem. Drawn on a 2D canvas with its own projection,
// so there is no library and nothing leaves the site. With reduced motion it holds still.

// Two geometries share one drawing: a wide stage beside the headline, and a tall one for phones,
// where the disc is seen from higher up, fills the screen edge to edge and carries larger marks.
const WIDE = {width:600, height:520, cx:300, cy:286, focal:900, reach:0.86, elevation:0.8, mark:1.12, text:1, slack:4};
const TALL = {width:400, height:452, cx:200, cy:232, focal:900, reach:0.79, elevation:1.06, mark:1.28, text:1.12, slack:9};
// The module is also imported by tests, where there is no window.
const phone = typeof window !== 'undefined' && window.matchMedia ? window.matchMedia('(max-width: 560px)') : {matches:false};
let SIZE = phone.matches ? TALL : WIDE;
const TAU = Math.PI * 2;
const FADE = 250, BADGE = 7.5;
const number = value => Number.isFinite(Number(value)) ? Number(value) : 0;

// One mark per employer. It stands where the employer's best match stands and carries the state of all
// its roles: saved if any is saved, passed only if every one is, new if any is. Opening it opens the best
// role that has not been passed. Roles without an employer name keep a mark each.
export function mergeMarks(nodes) {
  const groups = new Map();
  for (const node of Array.isArray(nodes) ? nodes : []) {
    if (!node || node.id == null) continue;
    const key = node.company ? `company:${node.company}` : `role:${node.id}`;
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(node);
  }
  return [...groups].map(([key, roles]) => {
    const best = list => list.reduce((lead, node) => number(node.fit) > number(lead.fit) ? node : lead, list[0]);
    const lead = best(roles), open = roles.filter(node => !node.passed);
    return {key, id:(open.length ? best(open) : lead).id, ids:new Set(roles.map(node => node.id)), count:roles.length, company:lead.company, fit:number(lead.fit),
      x:number(lead.x), z:number(lead.z), angle:number(lead.angle), height:Math.max(0, number(lead.height)), logo:lead.logo || null, monogram:String(lead.monogram ?? ''),
      saved:roles.some(node => node.saved), passed:roles.every(node => node.passed), isNew:roles.some(node => node.isNew)};
  });
}

export function createField(canvas, {onOpen, onHover}) {
  const context = canvas.getContext('2d');
  const calm = window.matchMedia('(prefers-reduced-motion: no-preference)');
  const still = () => !calm.matches;
  const images = new Map();
  let data = {nodes:[], rings:[], spokes:[], labels:[], outer:240, mid:150, core:30};
  let marks = [];
  let palette = {};
  let spin = -0.5, beam = 0, lean = 0, tilt = 0;
  let velocity = 0, hoverKey = null, litId = null, born = 0, last = 0, frame = 0, visible = true, dragging = null, scale = 1, held = false;

  const readPalette = () => {
    const style = getComputedStyle(document.documentElement);
    const value = name => style.getPropertyValue(name).trim();
    palette = {surface:value('--surface'), deep:value('--deep'), line:value('--line'), soft:value('--line-soft'), ink:value('--ink'), faint:value('--faint'),
      signal:value('--signal'), signalInk:value('--signal-ink') || '#14165a', hot:value('--hot'), hotInk:value('--hot-ink'), night:value('--night')};
  };

  // Disc space: x and z lie on the disc, y rises from it. Returns screen position, depth and scale.
  const project = (x, y, z) => {
    const turn = spin + lean, cos = Math.cos(turn), sin = Math.sin(turn);
    const rx = (x * cos - z * sin) * SIZE.reach, rz = (x * sin + z * cos) * SIZE.reach;
    const angle = SIZE.elevation + tilt, up = Math.cos(angle), flat = Math.sin(angle);
    const depth = rz * up - y * flat;
    const size = SIZE.focal / (SIZE.focal + depth);
    return {x:SIZE.cx + rx * size, y:SIZE.cy + (rz * flat - y * up) * size, depth, size};
  };

  const ring = radius => {
    context.beginPath();
    for (let step = 0; step <= 72; step++) {
      const point = project(Math.cos(step / 72 * TAU) * radius, 0, Math.sin(step / 72 * TAU) * radius);
      if (step) context.lineTo(point.x, point.y); else context.moveTo(point.x, point.y);
    }
    context.closePath();
  };

  // A logo is fetched once. The moment it loads is kept so the mark can fade it in over its monogram.
  const image = (file, now) => {
    if (!file) return null;
    if (!images.has(file)) {
      const entry = {picture:new Image(), loadedAt:null};
      entry.picture.onload = () => {entry.loadedAt ??= performance.now(); if (still()) draw(performance.now());};
      entry.picture.src = `logos/${file}`;
      images.set(file, entry);
    }
    const entry = images.get(file);
    if (entry.ready) return entry;
    if (!(entry.picture.complete && entry.picture.naturalWidth && entry.picture.naturalHeight)) return null;
    // Ready before its load event was heard: the fade starts now and is never restarted.
    entry.loadedAt ??= now;
    entry.ready = true;
    return entry;
  };
  // How far a logo has faded in, 0 to 1. With reduced motion, or with no load time on record, it is simply there.
  const shown = (entry, now) => still() || entry.loadedAt == null ? 1 : Math.max(0, Math.min(1, (now - entry.loadedAt) / FADE));

  function draw(now) {
    const width = canvas.clientWidth;
    // Nothing is drawn until the data and the palette have arrived: without colours the disc would be painted black.
    // Nor while something covers the field (hold) or the tab is hidden: it is drawn again when that ends.
    if (!width || !palette.surface || held || document.visibilityState !== 'visible') return;
    SIZE = phone.matches ? TALL : WIDE;
    const ratio = Math.min(2, window.devicePixelRatio || 1);
    scale = width / SIZE.width;
    const pixelWidth = Math.round(width * ratio), pixelHeight = Math.round(width * SIZE.height / SIZE.width * ratio);
    if (canvas.width !== pixelWidth || canvas.height !== pixelHeight) {canvas.width = pixelWidth; canvas.height = pixelHeight;}
    context.setTransform(scale * ratio, 0, 0, scale * ratio, 0, 0);
    context.clearRect(0, 0, SIZE.width, SIZE.height);
    // A frame's timestamp can precede the moment the data arrived; a negative age would draw negative sizes.
    const age = Math.max(0, (now - born) / 1000);
    const grow = Math.min(1, age / 0.9), eased = 1 - Math.pow(1 - grow, 3);

    // The disc: two flat tones, rings, spokes.
    context.globalAlpha = eased;
    ring(data.outer * eased); context.fillStyle = palette.surface; context.fill();
    ring(data.mid * eased); context.fillStyle = palette.deep; context.fill();
    context.lineWidth = 1;
    for (const {radius, best} of data.rings) {
      ring(radius * eased);
      context.strokeStyle = best ? palette.hot : palette.line; context.lineWidth = best ? 2 : 1; context.stroke();
    }
    context.strokeStyle = palette.soft; context.lineWidth = 1;
    for (const angle of data.spokes) {
      const a = project(Math.cos(angle) * 48, 0, Math.sin(angle) * 48), b = project(Math.cos(angle) * data.outer * eased, 0, Math.sin(angle) * data.outer * eased);
      context.beginPath(); context.moveTo(a.x, a.y); context.lineTo(b.x, b.y); context.stroke();
    }

    // The beam: a bright edge with a fading wake behind it.
    if (!still()) {
      for (let slice = 0; slice < 14; slice++) {
        const from = beam - slice * 0.045, to = from - 0.045;
        const a = project(Math.cos(from) * data.outer, 0, Math.sin(from) * data.outer), b = project(Math.cos(to) * data.outer, 0, Math.sin(to) * data.outer), c = project(0, 0, 0);
        context.beginPath(); context.moveTo(c.x, c.y); context.lineTo(a.x, a.y); context.lineTo(b.x, b.y); context.closePath();
        context.globalAlpha = eased * 0.34 * (1 - slice / 14); context.fillStyle = palette.hot; context.fill();
      }
      const edge = project(Math.cos(beam) * data.outer, 0, Math.sin(beam) * data.outer), centre = project(0, 0, 0);
      context.globalAlpha = eased; context.strokeStyle = palette.hot; context.lineWidth = 2.5; context.lineCap = 'round';
      context.beginPath(); context.moveTo(centre.x, centre.y); context.lineTo(edge.x, edge.y); context.stroke();
    }

    // Sector names ride the rim; the far side dims.
    context.textAlign = 'center'; context.textBaseline = 'middle';
    for (const {angle, text} of data.labels) {
      const rim = data.outer + (SIZE === TALL ? 22 : 30);
      const point = project(Math.cos(angle) * rim, 0, Math.sin(angle) * rim);
      context.font = `600 ${Math.round(13 * SIZE.text * point.size)}px Archivo, sans-serif`;
      // A name that would run off the side fades out until the turn brings it back. A field that holds still
      // never turns, so there every name is kept at full strength and inside the canvas.
      const half = context.measureText(text).width / 2;
      const room = Math.min(point.x, SIZE.width - point.x) - half;
      context.globalAlpha = still() ? eased : eased * (point.depth > 0 ? 0.75 : 1) * Math.max(0, Math.min(1, (room - 2) / 14));
      const x = still() ? Math.max(half + 4, Math.min(SIZE.width - half - 4, point.x)) : point.x;
      context.fillStyle = palette.ink; context.fillText(text, x, point.y);
    }
    context.font = `500 ${Math.round(11 * SIZE.text)}px Archivo, sans-serif`; context.fillStyle = palette.faint;
    for (const {radius, label} of data.rings) {
      const point = project(radius, 0, 0);
      context.globalAlpha = eased * (still() ? 1 : point.depth > 0 ? 0.75 : 0.9); context.fillText(label, point.x, point.y - 9);
    }

    // Employers and the mr.x core share one depth order, far to near.
    const things = marks.map((node, index) => {
      const rise = Math.min(1, Math.max(0, (age - 0.35 - index * 0.022) / 0.5));
      const up = 1 - Math.pow(1 - rise, 3);
      // A mark lifts for a moment as the beam passes over it.
      const behind = ((beam - node.angle) % TAU + TAU) % TAU;
      const pulse = still() ? 0 : Math.max(0, 1 - behind / 0.7);
      const height = (node.height + pulse * 12) * up;
      return {node, up, pulse, base:project(node.x, 0, node.z), top:project(node.x, height, node.z)};
    });
    things.push({core:true, base:project(0, 0, 0), top:project(0, 26 * eased, 0)});
    things.sort((a, b) => b.top.depth - a.top.depth);
    for (const thing of things) {
      const {base, top} = thing;
      if (thing.core) {
        context.globalAlpha = eased;
        const radius = Math.max(0, data.core * top.size * eased) || 0;
        context.strokeStyle = palette.signal; context.lineWidth = 2; ring(data.core + 8); context.stroke();
        context.beginPath(); context.arc(top.x, top.y, radius, 0, TAU); context.fillStyle = palette.hot; context.fill();
        context.font = `800 ${Math.round(17 * top.size)}px Archivo, sans-serif`; context.fillStyle = palette.hotInk;
        context.save(); context.translate(top.x, top.y); context.scale(0.72, 1); context.fillText('mr.x', 0, 1); context.restore();
        continue;
      }
      const {node, up, pulse} = thing;
      if (!up) continue;
      const active = node.key === hoverKey || node.ids.has(litId);
      const radius = Math.max(0, data.radius * SIZE.mark * top.size * (active ? 1.45 : 1 + pulse * 0.22) * up) || 0;
      const alpha = (node.passed ? 0.3 : 1) * up;
      context.globalAlpha = alpha;
      context.strokeStyle = active || pulse > 0.2 ? palette.hot : palette.line; context.lineWidth = 1.5;
      context.beginPath(); context.moveTo(base.x, base.y); context.lineTo(top.x, top.y); context.stroke();
      context.beginPath(); context.ellipse(base.x, base.y, Math.max(0, 4 * base.size), Math.max(0, 2.4 * base.size), 0, 0, TAU); context.fillStyle = palette.night; context.fill();
      context.beginPath(); context.arc(top.x, top.y, radius, 0, TAU); context.fillStyle = '#fff'; context.fill();
      // The monogram holds the disc until the logo has loaded, then the logo fades in over it.
      const entry = image(node.logo, now), fade = entry ? shown(entry, now) : 0;
      if (fade < 1) {
        context.globalAlpha = alpha * (1 - fade);
        context.font = `700 ${Math.max(1, Math.round(11 * top.size))}px Archivo, sans-serif`; context.fillStyle = palette.hotInk; context.fillText(node.monogram, top.x, top.y);
      }
      if (entry && fade > 0 && radius > 2) {
        const picture = entry.picture;
        context.globalAlpha = alpha * fade;
        context.save(); context.beginPath(); context.arc(top.x, top.y, Math.max(0, radius - 1.5), 0, TAU); context.clip();
        const fit = Math.min((radius * 2 - 3) / picture.naturalWidth, (radius * 2 - 3) / picture.naturalHeight);
        if (fit > 0) context.drawImage(picture, top.x - picture.naturalWidth * fit / 2, top.y - picture.naturalHeight * fit / 2, picture.naturalWidth * fit, picture.naturalHeight * fit);
        context.restore();
      }
      context.globalAlpha = alpha;
      context.beginPath(); context.arc(top.x, top.y, radius, 0, TAU);
      context.strokeStyle = node.saved ? palette.signal : active ? palette.hot : palette.deep; context.lineWidth = node.saved || active ? 3 : 1.5; context.stroke();
      if (node.isNew) {context.beginPath(); context.arc(top.x + radius * 0.72, top.y - radius * 0.72, Math.max(0, 4.5 * top.size), 0, TAU); context.fillStyle = palette.hot; context.fill(); context.strokeStyle = palette.night; context.lineWidth = 1.5; context.stroke();}
      // More than one role here: the count sits at the lower right. It keeps a readable size however far away the mark is and however small the stage is drawn.
      if (node.count > 1) {
        const text = node.count > 99 ? '99+' : String(node.count);
        const disc = Math.max(0, BADGE * SIZE.text * Math.min(1.6, Math.max(1, 1 / (scale || 1))) * (active ? 1.15 : 1) * up) || 0, wide = text.length > 1;
        const x = top.x + radius * 0.74, y = top.y + radius * 0.74;
        context.beginPath(); context.arc(x, y, disc, 0, TAU); context.fillStyle = palette.signal; context.fill();
        context.strokeStyle = palette.signalInk; context.lineWidth = 1.25; context.stroke();
        if (disc > 3) {
          context.font = `800 ${Math.max(1, Math.round(disc * (wide ? 1.1 : 1.4)))}px Archivo, sans-serif`; context.fillStyle = palette.signalInk;
          context.fillText(text, x, y + 0.5);
        }
      }
      node.screen = {x:top.x, y:top.y, radius, depth:top.depth};
    }
    context.globalAlpha = 1;
  }

  function tick(now) {
    frame = 0;
    const elapsed = Math.min(0.05, (now - last) / 1000 || 0);
    last = now;
    if (!dragging) {spin += (0.085 + velocity) * elapsed; velocity *= Math.pow(0.08, elapsed);}
    beam += 1.15 * elapsed;
    // One bad frame must never stop the field: the loop is scheduled again whatever the draw does.
    try {draw(now);} finally {schedule();}
  }
  const running = () => visible && !held && document.visibilityState === 'visible' && !still() && canvas.isConnected;
  function schedule() {if (!frame && running()) frame = requestAnimationFrame(tick);}
  // Back in view: one frame at once, then the loop. tick() caps the elapsed time, so the disc carries on from where it was.
  const resume = () => {draw(performance.now()); schedule();};
  const pause = () => {if (frame) cancelAnimationFrame(frame); frame = 0;};

  const nearest = event => {
    const box = canvas.getBoundingClientRect();
    const x = (event.clientX - box.left) / scale, y = (event.clientY - box.top) / scale;
    let found = null;
    for (const node of marks) {
      if (!node.screen) continue;
      const distance = Math.hypot(node.screen.x - x, node.screen.y - y);
      if (distance <= node.screen.radius + SIZE.slack && (!found || node.screen.depth < found.screen.depth)) found = node;
    }
    return found;
  };

  canvas.addEventListener('pointermove', event => {
    const box = canvas.getBoundingClientRect();
    if (dragging) {
      const moved = event.clientX - dragging.x;
      if (Math.abs(event.clientX - dragging.start) > 6) dragging.moved = true;
      spin -= moved / (160 * scale); velocity = -moved / (160 * scale) * 30; dragging.x = event.clientX;
      if (still()) draw(performance.now());
      return;
    }
    // The disc leans a little toward the pointer.
    lean = ((event.clientX - box.left) / box.width - 0.5) * -0.22;
    tilt = ((event.clientY - box.top) / box.height - 0.5) * 0.14;
    const node = nearest(event);
    // Hover reports the role a tap would open.
    const changed = (node?.key || null) !== hoverKey;
    hoverKey = node?.key || null;
    if (changed) canvas.classList.toggle('pointing', Boolean(node));
    if (node) onHover({id:node.id, x:node.screen.x * scale, y:(node.screen.y - node.screen.radius) * scale});
    else if (changed) onHover(null);
    if (still()) draw(performance.now());
  });
  canvas.addEventListener('pointerdown', event => {
    if (event.button > 0) return;
    dragging = {x:event.clientX, start:event.clientX, moved:false, target:nearest(event)};
    canvas.setPointerCapture?.(event.pointerId);
  });
  const release = event => {
    if (!dragging) return;
    const {moved, target} = dragging;
    dragging = null;
    if (!moved && target && event.type === 'pointerup') onOpen(target.id);
  };
  canvas.addEventListener('pointerup', release);
  canvas.addEventListener('pointercancel', release);
  canvas.addEventListener('pointerleave', () => {if (!dragging) {hoverKey = null; lean = 0; tilt = 0; canvas.classList.remove('pointing'); onHover(null); if (still()) draw(performance.now());}});

  if ('IntersectionObserver' in window) new IntersectionObserver(entries => {visible = entries[0].isIntersecting; schedule();}).observe(canvas);
  document.addEventListener('visibilitychange', () => {if (document.visibilityState === 'visible') resume(); else pause();});
  window.addEventListener('resize', () => draw(performance.now()));
  document.fonts?.ready.then(() => draw(performance.now()));

  return {
    // Positions arrive in the flat field's 600-unit square; the centre becomes the origin of the disc.
    set(next, arrive) {
      readPalette();
      data = next;
      marks = mergeMarks(next.nodes);
      if (!marks.some(mark => mark.key === hoverKey)) hoverKey = null;
      if (arrive || !born) born = still() ? -1e7 : performance.now();
      draw(performance.now());
      schedule();
    },
    light(id) {litId = id ?? null; if (still()) draw(performance.now());},
    // Held while a dialog covers the field: no drawing and no frames until it is released.
    hold(flag) {
      if (held === Boolean(flag)) return;
      held = Boolean(flag);
      if (held) pause(); else resume();
    },
  };
}
