// Motion for mr.x. Everything here is an enhancement: content is complete without it,
// and every entry point returns early when the visitor prefers reduced motion.
// The Web Animations API is used throughout, so nothing depends on inline style attributes.

export const EASE = 'cubic-bezier(.22,1,.36,1)';
const OUT = 'cubic-bezier(.4,0,1,1)';
// A hidden tab pauses animation; skipping keeps content from waiting on an arrival nobody is watching.
export const allowed = () => document.visibilityState === 'visible' && window.matchMedia('(prefers-reduced-motion: no-preference)').matches;
const play = (element, frames, options) => element.animate(frames, {easing:EASE, fill:'backwards', ...options});

/* Headline: each word rises out of its own line. */
export function riseWords(heading) {
  if (!allowed()) return;
  const wrap = node => {
    for (const child of [...node.childNodes]) {
      if (child.nodeType === Node.TEXT_NODE) {
        const fragment = document.createDocumentFragment();
        for (const part of child.textContent.split(/(\s+)/)) {
          if (!part) continue;
          if (/^\s+$/.test(part)) {fragment.append(' '); continue;}
          const mask = document.createElement('span'); mask.className = 'word';
          const inner = document.createElement('span'); inner.textContent = part;
          mask.append(inner); fragment.append(mask);
        }
        child.replaceWith(fragment);
      } else if (child.nodeType === Node.ELEMENT_NODE) wrap(child);
    }
  };
  wrap(heading);
  heading.querySelectorAll('.word > span').forEach((word, index) => play(word, [{transform:'translateY(112%)'}, {transform:'translateY(0)'}], {duration:760, delay:60 + index * 70}));
}

/* Numbers count up to their value. */
export function countUp(element, duration = 900) {
  const node = element?.firstChild;
  if (!allowed() || !node || node.nodeType !== Node.TEXT_NODE) return;
  const target = Number(node.textContent);
  if (!Number.isFinite(target) || target < 2) return;
  const started = performance.now();
  const tick = now => {
    const progress = Math.min(1, (now - started) / duration);
    node.textContent = String(Math.round(target * (1 - Math.pow(1 - progress, 3))));
    if (progress < 1 && element.isConnected) requestAnimationFrame(tick); else node.textContent = String(target);
  };
  node.textContent = '0';
  requestAnimationFrame(tick);
  // A background tab pauses animation frames; never leave a wrong number behind.
  setTimeout(() => {if (element.isConnected) node.textContent = String(target);}, duration + 400);
}

/* The field's first arrival: rings draw, the core lands, and a sweep turns once, raising each mark as it passes. */
export function sweepField(svg, centre, outer, start) {
  if (!allowed()) return;
  const total = 1500;
  svg.querySelectorAll('.zone').forEach((zone, index) => play(zone, [{transform:'scale(.2)', opacity:0}, {transform:'scale(1)', opacity:1}], {duration:700, delay:index * 90}));
  svg.querySelectorAll('.ring').forEach((ring, index) => {
    const length = 2 * Math.PI * Number(ring.getAttribute('r'));
    play(ring, [{strokeDasharray:`${length}`, strokeDashoffset:`${length}`}, {strokeDasharray:`${length}`, strokeDashoffset:'0'}], {duration:900, delay:120 + index * 110});
  });
  svg.querySelectorAll('.spoke, .sector-label, .ring-label').forEach(mark => play(mark, [{opacity:0}, {opacity:1}], {duration:500, delay:500}));
  const core = svg.querySelectorAll('.you, .you-halo, .you-label');
  core.forEach((part, index) => play(part, [{transform:'scale(0)'}, {transform:'scale(1.14)', offset:.7}, {transform:'scale(1)'}], {duration:620, delay:index * 60}));
  const beam = document.createElementNS('http://www.w3.org/2000/svg', 'line');
  beam.setAttribute('class', 'beam');
  beam.setAttribute('x1', centre); beam.setAttribute('y1', centre); beam.setAttribute('x2', centre + outer); beam.setAttribute('y2', centre);
  svg.insertBefore(beam, svg.querySelector('.node'));
  play(beam, [{transform:`rotate(${start}deg)`, opacity:0}, {opacity:1, offset:.08}, {opacity:1, offset:.9}, {transform:`rotate(${start + 360}deg)`, opacity:0}], {duration:total + 260, delay:260, easing:'cubic-bezier(.45,.05,.3,1)'}).finished.then(() => beam.remove(), () => beam.remove());
  svg.querySelectorAll('.node').forEach(node => {
    const angle = Math.atan2(Number(node.dataset.y) - centre, Number(node.dataset.x) - centre) * 180 / Math.PI;
    const turn = ((angle - start) % 360 + 360) % 360 / 360;
    const body = node.querySelector('.node-body');
    play(body, [{transform:'scale(0)', opacity:0}, {transform:'scale(1.25)', opacity:1, offset:.6}, {transform:'scale(1)', opacity:1}], {duration:460, delay:300 + turn * total});
  });
}

/* A list arrives as a list: the rows in view rise in order, the rest as they are reached. */
let rowWatcher;
export function revealRows(container) {
  rowWatcher?.disconnect();
  if (!allowed() || !container || !('IntersectionObserver' in window)) return;
  let order = 0;
  rowWatcher = new IntersectionObserver(entries => {
    for (const entry of entries) {
      if (!entry.isIntersecting) continue;
      rowWatcher.unobserve(entry.target);
      play(entry.target, [{opacity:0, transform:'translateY(18px)'}, {opacity:1, transform:'none'}], {duration:520, delay:Math.min(order++, 7) * 55, fill:'backwards'});
    }
    setTimeout(() => {order = 0;}, 120);
  }, {rootMargin:'0px 0px -6% 0px'});
  container.querySelectorAll('.row').forEach(row => rowWatcher.observe(row));
}

/* A passed row folds away so the list closes over it. */
export function foldAway(row, done) {
  if (!allowed() || !row) {done(); return;}
  const height = row.getBoundingClientRect().height;
  row.classList.add('folding');
  const animation = row.animate([{height:`${height}px`, opacity:1, transform:'none'}, {height:`${height}px`, opacity:0, transform:'translateX(28px)', offset:.45}, {height:'0px', paddingTop:'0px', paddingBottom:'0px', borderBottomWidth:'0px', opacity:0, transform:'translateX(28px)'}], {duration:300, easing:OUT, fill:'forwards'});
  let finished = false;
  const end = () => {if (!finished) {finished = true; done();}};
  animation.finished.then(end, end);
  setTimeout(end, 420);
}

/* Saving sends a mark from the role to the Saved tab, which takes it with a bump. */
export function flyTo(from, to, tone = 'signal') {
  if (!allowed() || !from || !to) return;
  const a = from.getBoundingClientRect(), b = to.getBoundingClientRect();
  if (!a.width || !b.width) return;
  const dot = document.createElement('span');
  dot.className = `flyer ${tone}`;
  (document.querySelector('dialog[open]') || document.body).append(dot);
  const x0 = a.left + a.width / 2, y0 = a.top + a.height / 2, x1 = b.left + b.width / 2, y1 = b.top + b.height / 2;
  const lift = Math.min(160, Math.abs(x1 - x0) * .35 + 60) * (y1 < y0 ? -1 : 1);
  const frames = [0, .25, .5, .75, 1].map(t => {
    const x = x0 + (x1 - x0) * t, y = y0 + (y1 - y0) * t - Math.sin(t * Math.PI) * Math.abs(lift) * (y1 < y0 ? 1 : -1);
    return {transform:`translate(${x}px,${y}px) scale(${1 - t * .45})`, opacity:t === 1 ? .2 : 1, offset:t};
  });
  dot.animate(frames, {duration:620, easing:'cubic-bezier(.5,0,.3,1)'}).finished.then(() => {dot.remove(); bump(to);}, () => dot.remove());
  setTimeout(() => dot.remove(), 900);
}

export function bump(element) {
  if (!allowed() || !element) return;
  element.animate([{transform:'scale(1)'}, {transform:'scale(1.32)', offset:.4}, {transform:'scale(1)'}], {duration:420, easing:EASE});
}

/* The logo travels from the row into the role file, so the file is visibly that role. */
export function carry(fromLogo, toLogo) {
  if (!allowed() || !fromLogo || !toLogo) return;
  const a = fromLogo.getBoundingClientRect(), b = toLogo.getBoundingClientRect();
  if (!a.width || !b.width) return;
  const ghost = fromLogo.cloneNode(true);
  ghost.classList.add('ghost');
  toLogo.closest('dialog').append(ghost);
  toLogo.classList.add('awaiting');
  const end = () => {ghost.remove(); toLogo.classList.remove('awaiting');};
  ghost.animate([
    {transform:`translate(${a.left}px,${a.top}px) scale(${a.width / b.width})`},
    {transform:`translate(${b.left}px,${b.top}px) scale(1)`},
  ], {duration:460, easing:EASE}).finished.then(end, end);
  setTimeout(end, 700);
}

/* Bars and strips fill from the left when a file or card appears. */
export function fillBars(scope) {
  if (!allowed() || !scope) return;
  scope.querySelectorAll('.bar .fill, .strip .fill').forEach((fill, index) => play(fill, [{transform:'scaleX(0)'}, {transform:'scaleX(1)'}], {duration:640, delay:140 + Math.min(index, 8) * 55}));
}

/* A short burst when a collection is finished. */
export function burst(origin) {
  if (!allowed() || !origin) return;
  const box = origin.getBoundingClientRect();
  const host = origin.closest('dialog[open]') || document.body;
  for (let index = 0; index < 18; index++) {
    const dot = document.createElement('span');
    dot.className = `flyer spark ${index % 3 === 0 ? 'hot' : index % 3 === 1 ? 'signal' : 'ink'}`;
    host.append(dot);
    const angle = index / 18 * Math.PI * 2 + (index % 2) * .2, reach = 70 + (index % 5) * 22;
    const x = box.left + box.width / 2, y = box.top + box.height / 2;
    dot.animate([
      {transform:`translate(${x}px,${y}px) scale(.4)`, opacity:1},
      {transform:`translate(${x + Math.cos(angle) * reach}px,${y + Math.sin(angle) * reach}px) scale(1)`, opacity:1, offset:.6},
      {transform:`translate(${x + Math.cos(angle) * reach * 1.15}px,${y + Math.sin(angle) * reach * 1.15 + 26}px) scale(.2)`, opacity:0},
    ], {duration:900, delay:260, easing:'cubic-bezier(.2,.7,.3,1)', fill:'both'}).finished.then(() => dot.remove(), () => dot.remove());
    setTimeout(() => dot.remove(), 1500);
  }
}

/* The navigation's marker slides to the current destination. */
export function placeMarker(nav) {
  const marker = nav.querySelector('.nav-pill');
  const active = nav.querySelector('.nav.active');
  if (!marker || !active) return;
  const compact = window.matchMedia('(max-width: 860px)').matches;
  const width = compact ? 56 : active.offsetWidth, height = compact ? 30 : active.offsetHeight;
  const left = active.offsetLeft + (active.offsetWidth - width) / 2;
  const top = compact ? active.offsetTop + 6 : active.offsetTop;
  marker.style.width = `${width}px`; marker.style.height = `${height}px`;
  marker.style.transform = `translate(${left}px,${top}px)`;
  marker.hidden = false;
  // The first placement is immediate; only later moves slide.
  setTimeout(() => marker.classList.add('ready'), 60);
}

/* View changes cross-fade through the browser's view transition where it exists. */
export function changeView(update) {
  if (!allowed() || !document.startViewTransition) {update(); return;}
  try {document.startViewTransition(update);} catch {update();}
}

/* The review card follows the hand: drag right to save, left to pass, release early to put it back. */
export function dragCard(host, decide) {
  let drag = null;
  const card = () => host.querySelector('.card[data-card]:not(.out-pass):not(.out-save)');
  host.addEventListener('pointerdown', event => {
    const target = card();
    if (!allowed() || !target || !target.contains(event.target) || event.button > 0) return;
    drag = {target, x:event.clientX, y:event.clientY, dx:0, moved:false, id:event.pointerId};
  });
  host.addEventListener('pointermove', event => {
    if (!drag || event.pointerId !== drag.id) return;
    drag.dx = event.clientX - drag.x;
    const dy = event.clientY - drag.y;
    if (!drag.moved) {
      if (Math.abs(drag.dx) < 8 || Math.abs(dy) > Math.abs(drag.dx)) {if (Math.abs(dy) > 12) drag = null; return;}
      drag.moved = true; drag.target.setPointerCapture?.(drag.id); drag.target.classList.add('dragging');
    }
    const pull = Math.max(-1, Math.min(1, drag.dx / 140));
    drag.target.style.transform = `translate(${drag.dx}px,${Math.abs(drag.dx) * .04}px) rotate(${pull * 7}deg)`;
    drag.target.dataset.lean = pull > .35 ? 'save' : pull < -.35 ? 'pass' : '';
    drag.target.style.setProperty('--lean', String(Math.min(1, Math.abs(pull))));
  });
  const release = event => {
    if (!drag || event.pointerId !== drag.id) return;
    const {target, dx, moved} = drag;
    drag = null;
    if (!moved) return;
    target.classList.remove('dragging');
    if (Math.abs(dx) > 110) {
      // The exit continues from where the hand let go.
      target.style.setProperty('--from', target.style.transform);
      decide(dx > 0 ? 'save' : 'pass');
      return;
    }
    const from = target.style.transform;
    target.style.transform = ''; target.dataset.lean = '';
    target.animate([{transform:from}, {transform:'none'}], {duration:420, easing:EASE});
  };
  host.addEventListener('pointerup', release);
  host.addEventListener('pointercancel', release);
}
