// spec_page_harness.js - runs the inline scripts of a page built by
// skills/spec-page/build.sh in node, on a small stub DOM, with a fake
// `window.claude`. Used by tests/test_spec_page.py (TestDecisionsScript).
// Not a browser check: the UI CHECK still opens the samples in a browser.
//
//   node spec_page_harness.js <page.html> '<scenario JSON>'
//
// Scenario: {"docs": {"<id>": {choice, note, by, at}},   decisions/ docs already saved
//            "me": "<user id>", "profiles": {"<user id>": {name?}}}
//            "actions": [{"click": "<selector>"} | {"input": "<selector>", "value": "<text>"}]   run in order after load
// Prints one JSON object: by ({id: text of the card's .sp-dec-by}),
// status ({id: text of the card's .sp-dec-status}), glance ({id: text of [data-sp-glance=id]}), msg (text of #sp-dec-msg),
// rows ({id of each tr with an id: hidden true/false}), scrolled (ids scrollIntoView was called on, in order),
// hint ({text, hidden} of .sp-fhint, null when there is none).
// Round 4: "probe": [{"sel": "<selector>", "attr": "<name>" | "hidden" | "text"}] prints probe: one list per
// item (the value of each matching element, in document order); "listen": ["<event>"] prints events: every
// event of those types fired on window, in order, as {type, detail}. Tables: tr.cells, td.cellIndex, td.colSpan.
// Events bubble from the target through its parents to document and window (click, input).
//
// The stub DOM parses the page's markup (script, style and title bodies are
// skipped) and innerHTML strings. Selectors: tag, #id, .class, [attr],
// [attr="v"], compounds of those, descendant chains, comma lists. Timers are
// recorded and never fire, so the page's 10 s "did not load" timer stays quiet.
"use strict";
const fs = require("fs");
const vm = require("vm");

const html = fs.readFileSync(process.argv[2], "utf8");
const scenario = JSON.parse(process.argv[3] || "{}");

// ---- the stub DOM
const VOID = new Set(["meta", "link", "br", "img", "input", "hr", "source", "wbr"]);
const RAW = new Set(["script", "style", "title", "textarea"]);
let activeElement = null;
const scrolled = [];
const docListeners = {}, winListeners = {};
function dispatch(target, type) {
  let stopped = false;
  const ev = { type, target, defaultPrevented: false, preventDefault() { this.defaultPrevented = true; }, stopPropagation() { stopped = true; } };
  for (let n = target; n && !stopped; n = n.parentNode) { (n.listeners && n.listeners[type] || []).slice().forEach(f => f.call(n, ev)); }
  if (!stopped) (docListeners[type] || []).slice().forEach(f => f(ev));
  if (!stopped) (winListeners[type] || []).slice().forEach(f => f(ev));
  return ev;
}

class Text {
  constructor(t) { this.nodeType = 3; this.data = t; this.parentNode = null; }
  get textContent() { return this.data; }
  set textContent(v) { this.data = String(v); }
}

class El {
  constructor(tag) {
    this.nodeType = 1; this.tagName = tag.toUpperCase(); this.attrs = {}; this.childNodes = [];
    this.parentNode = null; this.listeners = {}; this.style = {}; this.disabled = false; this._value = null;
    const self = this;
    this.dataset = new Proxy({}, {
      get(_, k) { const v = self.attrs["data-" + String(k).replace(/[A-Z]/g, c => "-" + c.toLowerCase())]; return v; },
      set(_, k, v) { self.attrs["data-" + String(k).replace(/[A-Z]/g, c => "-" + c.toLowerCase())] = String(v); return true; },
    });
    this.classList = {
      contains: c => self.className.split(/\s+/).includes(c),
      add: (...cs) => { cs.forEach(c => { if (!self.classList.contains(c)) self.className = (self.className + " " + c).trim(); }); },
      remove: (...cs) => { self.className = self.className.split(/\s+/).filter(x => x && !cs.includes(x)).join(" "); },
      toggle: (c, on) => { const has = self.classList.contains(c); const want = on === undefined ? !has : !!on; if (want) self.classList.add(c); else self.classList.remove(c); return want; },
    };
  }
  get children() { return this.childNodes.filter(n => n.nodeType === 1); }
  get cells() { return this.children.filter(n => n.tagName === "TD" || n.tagName === "TH"); }
  get rows() { return walk(this, []).filter(n => n.tagName === "TR"); }
  get tHead() { return this.children.find(n => n.tagName === "THEAD") || null; }
  get tBodies() { return this.children.filter(n => n.tagName === "TBODY"); }
  get cellIndex() { return this.parentNode ? this.parentNode.cells.indexOf(this) : -1; }
  get colSpan() { return Math.max(1, parseInt(this.attrs.colspan || "1", 10) || 1); }
  get id() { return this.attrs.id || ""; }
  set id(v) { this.attrs.id = String(v); }
  get className() { return this.attrs.class || ""; }
  set className(v) { this.attrs.class = String(v); }
  get hidden() { return "hidden" in this.attrs; }
  set hidden(v) { if (v) this.attrs.hidden = ""; else delete this.attrs.hidden; }
  get value() { return this._value !== null ? this._value : (this.tagName === "TEXTAREA" ? this.textContent : (this.attrs.value || "")); }
  set value(v) { this._value = String(v); }
  getAttribute(k) { return k in this.attrs ? this.attrs[k] : null; }
  setAttribute(k, v) { this.attrs[k] = String(v); }
  removeAttribute(k) { delete this.attrs[k]; }
  hasAttribute(k) { return k in this.attrs; }
  get textContent() { return this.childNodes.map(n => n.textContent).join(""); }
  set textContent(v) { this.childNodes = []; if (String(v)) this.appendChild(new Text(String(v))); }
  set innerHTML(s) { this.childNodes = []; parseInto(this, String(s)); }
  get innerHTML() { return this.textContent; }
  appendChild(n) { if (n.parentNode) n.parentNode.removeChild(n); n.parentNode = this; this.childNodes.push(n); return n; }
  append(...ns) { ns.forEach(n => this.appendChild(typeof n === "string" ? new Text(n) : n)); }
  replaceChildren(...ns) { this.childNodes = []; this.append(...ns); }
  removeChild(n) { this.childNodes = this.childNodes.filter(x => x !== n); n.parentNode = null; return n; }
  remove() { if (this.parentNode) this.parentNode.removeChild(this); }
  addEventListener(t, f) { (this.listeners[t] = this.listeners[t] || []).push(f); }
  removeEventListener() {}
  focus() { activeElement = this; }
  blur() { if (activeElement === this) activeElement = null; }
  scrollIntoView() { scrolled.push(this.id); }
  click() { dispatch(this, "click"); }
  getBoundingClientRect() { return { top: 0, left: 0, width: 0, height: 0, bottom: 0, right: 0 }; }
  querySelectorAll(sel) { return queryAll(this, sel); }
  querySelector(sel) { return queryAll(this, sel)[0] || null; }
  matches(sel) { return sel.split(",").some(s => matchChain(this, s.trim().replace(/\s*>\s*/g, " ").split(/\s+/))); }
  closest(sel) { let n = this; while (n && n.nodeType === 1) { if (n.matches(sel)) return n; n = n.parentNode; } return null; }
}

function parseInto(root, src) {
  const stack = [root];
  const re = /<!--[\s\S]*?-->|<!DOCTYPE[^>]*>|<\/([a-zA-Z0-9-]+)\s*>|<([a-zA-Z][a-zA-Z0-9-]*)((?:\s+[^\s=>\/]+(?:\s*=\s*(?:"[^"]*"|'[^']*'|[^\s>]+))?)*)\s*(\/?)>|([^<]+|<)/g;
  let m;
  while ((m = re.exec(src))) {
    const top = stack[stack.length - 1];
    if (m[1]) {
      const tag = m[1].toUpperCase();
      for (let i = stack.length - 1; i > 0; i--) if (stack[i].tagName === tag) { stack.length = i; break; }
    } else if (m[2]) {
      const tag = m[2].toLowerCase(), el = new El(tag);
      const attrRe = /([^\s=>\/]+)(?:\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s>]+)))?/g;
      let a;
      while ((a = attrRe.exec(m[3] || ""))) el.attrs[a[1].toLowerCase()] = a[2] !== undefined ? a[2] : a[3] !== undefined ? a[3] : a[4] !== undefined ? a[4] : "";
      top.appendChild(el);
      if (RAW.has(tag)) {
        const end = src.toLowerCase().indexOf("</" + tag, re.lastIndex);
        const body = src.slice(re.lastIndex, end < 0 ? src.length : end);
        if (tag === "textarea" || tag === "title") el.appendChild(new Text(body));
        if (tag === "script") el.code = body;
        re.lastIndex = end < 0 ? src.length : end;
      } else if (!VOID.has(tag) && !m[4]) stack.push(el);
    } else if (m[5] !== undefined) {
      top.appendChild(new Text(m[5].replace(/&amp;/g, "&").replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/&middot;/g, "·")));
    }
  }
}

function matchOne(el, sel) {
  // :not(<simple>) is checked on its own; '>' is read as a descendant step (lenient)
  const nots = [];
  sel = sel.replace(/:not\(([^)]*)\)/g, (_, x) => { nots.push(x); return ""; });
  if (nots.some(x => matchOne(el, x))) return false;
  if (!sel) return nots.length > 0;
  const re = /([a-zA-Z][a-zA-Z0-9-]*)|#([\w-]+)|\.([\w-]+)|\[([\w-]+)(?:="([^"]*)")?\]/g;
  let m, any = false;
  while ((m = re.exec(sel))) {
    any = true;
    if (m[1] && el.tagName !== m[1].toUpperCase()) return false;
    if (m[2] && el.id !== m[2]) return false;
    if (m[3] && !el.classList.contains(m[3])) return false;
    if (m[4] && (!(m[4] in el.attrs) || (m[5] !== undefined && el.attrs[m[4]] !== m[5]))) return false;
  }
  return any;
}
function matchChain(el, parts) {
  if (!matchOne(el, parts[parts.length - 1])) return false;
  let rest = parts.slice(0, -1), n = el.parentNode;
  while (rest.length && n && n.nodeType === 1) { if (matchOne(n, rest[rest.length - 1])) rest = rest.slice(0, -1); n = n.parentNode; }
  return rest.length === 0;
}
function walk(root, out) { root.childNodes.forEach(n => { if (n.nodeType === 1) { out.push(n); walk(n, out); } }); return out; }
function queryAll(root, sel) { const all = walk(root, []); return all.filter(el => el.matches(sel)); }

// ---- build the document
const doc = new El("html");
parseInto(doc, html);
const all = walk(doc, []);
const body = all.find(e => e.tagName === "BODY") || doc;
const timers = [];
const document = {
  documentElement: doc, body,
  get activeElement() { return activeElement; },
  getElementById: id => all.concat(walk(doc, [])).find(e => e.id === id) || null,
  querySelector: s => doc.querySelector(s),
  querySelectorAll: s => doc.querySelectorAll(s),
  createElement: t => new El(t),
  createTextNode: t => new Text(t),
  addEventListener: (t, f) => { (docListeners[t] = docListeners[t] || []).push(f); },
  removeEventListener() {},
};

// ---- the fake claude
const docs = scenario.docs || {};
const writes = [];
const db = {
  doc: path => ({ set: async body => { writes.push({ path, body }); } }),
  collection: () => ({
    onSnapshot(cb) {
      Promise.resolve().then(() => cb({ docChanges: () => Object.keys(docs).map(id => ({ type: "added", doc: { id, data: () => docs[id] } })) }));
      return () => {};
    },
  }),
};
const user = {
  id: async () => scenario.me || "",
  profiles: async ids => { const out = {}; ids.forEach(i => { if (scenario.profiles && scenario.profiles[i]) out[i] = scenario.profiles[i]; }); return out; },
};
const claude = { use: async n => (n === "db" ? db : n === "user" ? user : null) };

const sandbox = {
  document, console, claude, Promise, Date, JSON, Math, Object, Array, Set, Map, String, Number, Proxy, Event: class { constructor(t) { this.type = t; } },
  CustomEvent: class { constructor(t, o) { this.type = t; this.detail = o ? o.detail : null; } },
  setTimeout: (f, ms) => { timers.push({ f, ms }); return timers.length; }, clearTimeout() {}, setInterval: () => 0, clearInterval() {},
  addEventListener: (t, f) => { (winListeners[t] = winListeners[t] || []).push(f); }, removeEventListener() {},
  dispatchEvent: e => { (winListeners[e.type] || []).slice().forEach(f => f(e)); }, scrollTo() {}, scrollBy() {}, location: { hash: "" }, history: { replaceState() {} },
  IntersectionObserver: class { observe() {} disconnect() {} }, requestAnimationFrame: f => f(),
  getComputedStyle: () => ({ getPropertyValue: () => "" }), matchMedia: () => ({ matches: false, addEventListener() {} }),
};
sandbox.window = sandbox;
vm.createContext(sandbox);
const events = [];
(scenario.listen || []).forEach(t => sandbox.addEventListener(t, e => events.push({ type: e.type, detail: e.detail === undefined ? null : e.detail })));
for (const el of walk(doc, [])) {
  if (el.tagName === "SCRIPT" && el.code && !("src" in el.attrs)) {
    try { vm.runInContext(el.code, sandbox, { timeout: 5000 }); } catch (e) { process.stderr.write("script error: " + e.message + "\n"); }
  }
}

// let the async parts settle (no timer ever fires)
let rounds = 0;
let acted = false;
const settle = () => {
  if (rounds++ < 50) return setImmediate(settle);
  if (!acted) {
    acted = true;
    for (const a of scenario.actions || []) {
      if (a.click) { const el = document.querySelector(a.click); if (!el) { process.stderr.write("no element for " + a.click + "\n"); process.exit(3); } el.click(); }
      if (a.input) { const el = document.querySelector(a.input); if (!el) { process.stderr.write("no element for " + a.input + "\n"); process.exit(3); } el.value = a.value; dispatch(el, "input"); }
    }
    rounds = 0; return setImmediate(settle);
  }
  const rows = {};
  document.querySelectorAll("tr").forEach(tr => { if (tr.id) rows[tr.id] = tr.hidden; });
  const h = document.querySelector(".sp-fhint");
  const out = { rows, scrolled, hint: h ? { text: h.textContent, hidden: h.hidden } : null, by: {}, status: {}, glance: {}, msg: (document.getElementById("sp-dec-msg") || { textContent: "" }).textContent, writes: writes.length };
  document.querySelectorAll("[data-sp-glance]").forEach(g => { out.glance[g.getAttribute("data-sp-glance")] = g.textContent; });
  document.querySelectorAll(".sp-dec[data-id]").forEach(c => {
    const id = c.getAttribute("data-id");
    const by = c.querySelector(".sp-dec-by"), st = c.querySelector(".sp-dec-status");
    out.by[id] = by ? by.textContent : null;
    out.status[id] = st ? st.textContent : null;
  });
  out.events = events;
  out.probe = (scenario.probe || []).map(p => document.querySelectorAll(p.sel).map(el =>
    p.attr === "hidden" ? el.hidden : p.attr === "text" ? el.textContent : el.getAttribute(p.attr)));
  process.stdout.write(JSON.stringify(out) + "\n");
};
setImmediate(settle);
