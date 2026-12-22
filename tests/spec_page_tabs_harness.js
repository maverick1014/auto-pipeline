// Node harness for skills/spec-page/parts/tabs.js (tests/test_spec_page.py TestTabsScript).
// A fake page: a sticky .sp-bar with one .sp-toc of N links, N sections at fixed document tops,
// window scroll with a fake clock; scrollIntoView animates the scroll over 1.4 s in 100 ms steps
// (a 'scroll' event each step, then 'scrollend'). Usage: node harness.js <tabs.js> <scenario>
// Prints JSON {lit: [index of each lit link after each checkpoint]}.
// Scenarios centre-main / centre-plain: one .sp-diagram box 375 px wide holding an svg drawn 1200 px wide;
// centre-main marks the main column on the svg (data-sp-main-x="300", px from the svg's left edge).
// Prints also scrollLeft (the box's scrollLeft after load).
// Round 4, scenarios centre-table-fit / centre-table-wide / centre-table-plain: one .sp-tablewrap box 375 px wide
// holding a table 900 px wide (no diagram box). fit: tinted headers (th.is-diff, th.is-clear) at 500-620 and 620-740;
// wide: tinted headers at 300-560 and 560-900; plain: no tinted header. Prints tableLeft (the wrap's scrollLeft after load).
'use strict';
const fs = require('fs');
const [, , file, scenario] = process.argv;
let src = fs.readFileSync(file, 'utf8').replace(/^\s*<script>\s*/, '').replace(/<\/script>\s*$/, '');

let now = 1000000;
const timers = []; let tid = 0;
global.setTimeout = (fn, ms) => { const id = ++tid; timers.push({ id, at: now + (ms || 0), fn }); return id; };
global.clearTimeout = id => { const i = timers.findIndex(t => t.id === id); if (i >= 0) timers.splice(i, 1); };
global.requestAnimationFrame = fn => setTimeout(() => fn(now), 16);
global.cancelAnimationFrame = clearTimeout;
Date.now = () => now;
const advance = ms => {
  const end = now + ms;
  for (;;) {
    timers.sort((a, b) => a.at - b.at || a.id - b.id);
    const t = timers[0]; if (!t || t.at > end) break;
    timers.shift(); now = Math.max(now, t.at); t.fn();
  }
  now = end;
};

const VIEW_H = 700, BAR_H = 48;
const TOPS = [0, 800, 1600, 2400, 2700, 2900];   // the last two sections cannot reach the top
const PAGE_H = 3200;                               // max scrollY = 2500
const listeners = {};
const fire = type => (listeners[type] || []).slice().forEach(fn => fn({ type }));
const rootVars = {};
const root = { scrollHeight: PAGE_H, clientHeight: VIEW_H, scrollTop: 0, style: { setProperty: (k, v) => { rootVars[k] = v; } } };
global.window = {
  innerHeight: VIEW_H, scrollY: 0, pageYOffset: 0,
  addEventListener: (t, fn) => { (listeners[t] = listeners[t] || []).push(fn); },
  removeEventListener: (t, fn) => { listeners[t] = (listeners[t] || []).filter(f => f !== fn); },
  matchMedia: () => ({ matches: false }),
  scrollTo: (o, y) => setScroll(typeof o === 'object' ? o.top : y),
};
function setScroll(y) {
  y = Math.max(0, Math.min(PAGE_H - VIEW_H, y));
  window.scrollY = window.pageYOffset = root.scrollTop = y;
}
let anim = 0;
function animateTo(y) {
  y = Math.max(0, Math.min(PAGE_H - VIEW_H, y));
  const from = window.scrollY, my = ++anim;
  if (from === y) return;                       // a real browser fires nothing when it does not move
  for (let k = 1; k <= 14; k++) {
    setTimeout(() => { if (anim !== my) return; setScroll(from + (y - from) * k / 14); fire('scroll'); }, 100 * k);
  }
  setTimeout(() => { if (anim === my) fire('scrollend'); }, 1450);
}
function userScroll(y) { anim++; setScroll(y); fire('scroll'); setTimeout(() => fire('scrollend'), 120); }

const classList = () => {
  const s = new Set();
  return { add: c => s.add(c), remove: c => s.delete(c), contains: c => s.has(c),
           toggle: (c, on) => { if (on === undefined) on = !s.has(c); on ? s.add(c) : s.delete(c); return on; } };
};
const secs = TOPS.map((top, i) => ({
  id: 's' + i, style: {},
  getBoundingClientRect: () => ({ top: top - window.scrollY, height: 100 }),
  scrollIntoView(o) { const m = parseFloat(this.style.scrollMarginTop) || 0; (o && o.behavior === 'smooth') ? animateTo(top - m) : (setScroll(top - m), fire('scroll')); },
}));
const links = TOPS.map((_, i) => {
  const h = {};
  return { classList: classList(), offsetLeft: i * 80, offsetWidth: 70, closest: () => null,
           getAttribute: k => (k === 'href' ? '#s' + i : null),
           addEventListener: (t, fn) => { h[t] = fn; },
           click() { if (h.click) h.click({ preventDefault() {}, target: this }); } };
});
const toc = { hidden: false, offsetLeft: 0, scrollLeft: 0, clientWidth: 375, querySelectorAll: () => links };
const bar = {
  getBoundingClientRect: () => ({ height: BAR_H, top: 0 }),
  querySelectorAll: sel => (sel === '.sp-toc' ? [toc] : sel === '.sp-toc a' ? links : []),
  querySelector: sel => (sel === '.sp-toc' ? toc : null),
};
const svgAttrs = scenario === 'centre-main' ? { 'data-sp-main-x': '300' } : {};
const svg = {
  tagName: 'svg', offsetLeft: 0, attrs: svgAttrs,
  dataset: scenario === 'centre-main' ? { spMainX: '300' } : {},
  getAttribute: k => (k in svgAttrs ? svgAttrs[k] : null),
  hasAttribute: k => k in svgAttrs,
  getBoundingClientRect: () => ({ left: 0 - box.scrollLeft, width: 1200, top: 0, height: 300 }),
};
const box = {
  clientWidth: 375, scrollWidth: 1200, scrollLeft: 0, offsetLeft: 0, classList: classList(),
  getBoundingClientRect: () => ({ left: 0, width: 375, top: 0, height: 300 }),
  querySelector: sel => (/svg|data-sp-main-x/.test(sel) && (sel.indexOf('data-sp-main-x') < 0 || 'data-sp-main-x' in svgAttrs) ? svg : null),
  querySelectorAll: sel => (/svg|data-sp-main-x/.test(sel) && (sel.indexOf('data-sp-main-x') < 0 || 'data-sp-main-x' in svgAttrs) ? [svg] : []),
};
const TINT = { 'centre-table-fit': [[500, 120], [620, 120]], 'centre-table-wide': [[300, 260], [560, 340]], 'centre-table-plain': [] }[scenario] || [];
const wrapCls = new Set(['sp-tablewrap']);
const wrap = {
  clientWidth: 375, scrollWidth: 900, scrollLeft: 0, offsetLeft: 0, hidden: false,
  classList: { contains: c => wrapCls.has(c), add() {}, remove() {}, toggle() {} },
  matches: sel => /sp-tablewrap/.test(sel),
  getBoundingClientRect: () => ({ left: 0, width: 375, top: 0, height: 200 }),
};
const table = { tagName: 'TABLE', offsetLeft: 0, offsetWidth: 900, getBoundingClientRect: () => ({ left: 0 - wrap.scrollLeft, width: 900, top: 0, height: 200 }) };
const ths = TINT.map(([x, w], i) => ({
  tagName: 'TH', offsetLeft: x, offsetWidth: w, offsetParent: table,
  classList: { contains: c => c === (i ? 'is-clear' : 'is-diff'), add() {}, remove() {}, toggle() {} },
  matches: sel => sel.indexOf(i ? 'is-clear' : 'is-diff') >= 0,
  getBoundingClientRect: () => ({ left: x - wrap.scrollLeft, width: w, right: x + w - wrap.scrollLeft, top: 0, height: 30 }),
}));
const tintSel = sel => /is-diff|is-clear/.test(sel);
wrap.querySelectorAll = sel => (tintSel(sel) ? ths : /table/.test(sel) ? [table] : []);
wrap.querySelector = sel => wrap.querySelectorAll(sel)[0] || null;
const docListeners = {};
const boxes = /^centre-(main|plain)/.test(scenario || '') ? [box] : [];
const wraps = /^centre-table/.test(scenario || '') ? [wrap] : [];
global.document = {
  documentElement: root, scrollingElement: root, body: root,
  querySelector: sel => (sel === '.sp-bar' ? bar : null),
  querySelectorAll: sel => [].concat(/sp-diagram|sp-figure/.test(sel) ? boxes : [], /sp-tablewrap/.test(sel) ? wraps : []),
  getElementById: id => secs.find(s => s.id === id) || null,
  addEventListener: (t, fn) => { (docListeners[t] = docListeners[t] || []).push(fn); },
};

new Function(src)();
if (/^centre/.test(scenario || '')) { (docListeners.DOMContentLoaded || []).forEach(f => f({})); fire('load'); }
const lit = () => links.findIndex(a => a.classList.contains('is-on'));
const out = [];
if (scenario === 'bottom') {            // the reader scrolls to the end
  userScroll(1000); advance(2000); out.push(lit());
  userScroll(2500); advance(2000); out.push(lit());
} else if (scenario === 'click-last') { // a click on the last tab from the middle; the section cannot reach the top
  userScroll(1000); advance(2000);
  links[5].click(); out.push(lit()); advance(3000); out.push(lit());
} else if (scenario === 'click-last-at-end') { // already at the end: no scroll happens at all
  userScroll(2500); advance(2000);
  links[3].click(); advance(3000);
  links[5].click(); out.push(lit()); advance(3000); out.push(lit());
} else if (scenario === 'click-short') { // a click on a short tab that is not the last; stays lit until the reader scrolls
  userScroll(0); advance(2000);
  links[4].click(); advance(3000); out.push(lit());
  userScroll(1200); advance(2000); out.push(lit());
}
process.stdout.write(JSON.stringify({ lit: out, barH: rootVars['--sp-bar-h'] || null, scrollLeft: box.scrollLeft, tableLeft: wrap.scrollLeft }) + '\n');
