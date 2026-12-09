// HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
// a12-111 glui tests: a minimal DOM for node (no dependencies): parses the fixture HTML of GL's pages, CSS selectors of the kinds
// glui.js uses (tag, .class, #id, [attr], [attr="v"], [attr*="v"], descendant, comma groups), events with the capture and bubble
// phases, stopPropagation / stopImmediatePropagation / preventDefault, textContent, insertBefore / removeChild.
'use strict';
const VOID = new Set(['input', 'br', 'img', 'meta', 'link', 'hr']);

class Node {
  constructor(type, doc) { this.nodeType = type; this.ownerDocument = doc; this.parentNode = null; this.childNodes = []; this._l = []; }
  appendChild(c) { if (c.parentNode) c.parentNode.removeChild(c); c.parentNode = this; this.childNodes.push(c); return c; }
  insertBefore(c, ref) {
    if (!ref) return this.appendChild(c);
    if (c.parentNode) c.parentNode.removeChild(c);
    const i = this.childNodes.indexOf(ref);
    if (i < 0) throw new Error('NotFoundError');
    c.parentNode = this; this.childNodes.splice(i, 0, c); return c;
  }
  removeChild(c) { const i = this.childNodes.indexOf(c); if (i < 0) throw new Error('NotFoundError'); this.childNodes.splice(i, 1); c.parentNode = null; return c; }
  get nextSibling() { if (!this.parentNode) return null; const s = this.parentNode.childNodes; return s[s.indexOf(this) + 1] || null; }
  get children() { return this.childNodes.filter((c) => c.nodeType === 1); }
  get textContent() { return this.nodeType === 3 ? this.data : this.childNodes.map((c) => c.textContent).join(''); }
  set textContent(v) { this.childNodes = []; if (v !== '') { const t = new Node(3, this.ownerDocument); t.data = String(v); this.appendChild(t); } }
  addEventListener(type, fn, capture) { this._l.push({ type, fn, capture: !!(capture && (capture === true || capture.capture)) }); }
  removeEventListener(type, fn) { this._l = this._l.filter((l) => !(l.type === type && l.fn === fn)); }
  querySelectorAll(sel) { const out = []; walk(this, (n) => { if (n !== this && n.nodeType === 1 && n.matches(sel)) out.push(n); }); return out; }
  querySelector(sel) { return this.querySelectorAll(sel)[0] || null; }
  dispatchEvent(ev) { return dispatch(this, ev); }
}
class Element extends Node {
  constructor(tag, doc) { super(1, doc); this.tagName = tag.toUpperCase(); this.attrs = {}; }
  getAttribute(k) { return Object.prototype.hasOwnProperty.call(this.attrs, k) ? this.attrs[k] : null; }
  setAttribute(k, v) { this.attrs[k] = String(v); }
  hasAttribute(k) { return Object.prototype.hasOwnProperty.call(this.attrs, k); }
  get className() { return this.getAttribute('class') || ''; }
  set className(v) { this.setAttribute('class', v); }
  get id() { return this.getAttribute('id') || ''; }
  matches(sel) { return parseSel(sel).some((chain) => matchChain(this, chain)); }
  focus() { this.ownerDocument.activeElement = this; }
  click() { return dispatch(this, new Event('click')); }
}
class Document extends Node {
  constructor() {
    super(9, null); this.ownerDocument = this; this.cookie = ''; this.hidden = false; this.activeElement = null;
    this.documentElement = new Element('html', this); this.appendChild(this.documentElement);
    this.head = new Element('head', this); this.body = new Element('body', this);
    this.documentElement.appendChild(this.head); this.documentElement.appendChild(this.body);
  }
  createElement(t) { return new Element(t, this); }
}
class Event {
  constructor(type) { this.type = type; this.defaultPrevented = false; this._stop = false; this._now = false; this.target = null; }
  preventDefault() { this.defaultPrevented = true; }
  stopPropagation() { this._stop = true; }
  stopImmediatePropagation() { this._stop = true; this._now = true; }
}

function walk(n, f) { f(n); for (const c of n.childNodes.slice()) walk(c, f); }

function dispatch(target, ev) {
  ev.target = target;
  const path = []; for (let n = target; n; n = n.parentNode) path.unshift(n);
  const call = (n, phase) => {
    for (const l of n._l.slice()) {
      if (l.type !== ev.type) continue;
      if (phase === 'capture' && !l.capture) continue;
      if (phase === 'bubble' && l.capture) continue;
      ev.currentTarget = n; l.fn.call(n, ev);
      if (ev._now) return;
    }
  };
  for (let i = 0; i < path.length - 1 && !ev._stop; i++) call(path[i], 'capture');
  if (!ev._stop) call(target, 'target');
  for (let i = path.length - 2; i >= 0 && !ev._stop; i--) call(path[i], 'bubble');
  return !ev.defaultPrevented;
}

// selectors: "a b, c" -> [[compound, compound], [compound]]; compound = {tag, classes, id, attrs}
const CACHE = new Map();
function parseSel(sel) {
  if (CACHE.has(sel)) return CACHE.get(sel);
  const groups = sel.split(',').map((g) => g.trim()).filter(Boolean).map((g) => {
    const parts = g.match(/(?:[^\s\[]+|\[[^\]]*\])+/g) || [];
    return parts.map((p) => {
      const c = { tag: null, classes: [], id: null, attrs: [] };
      const re = /^(\*|[a-zA-Z][\w-]*)|\.([\w-]+)|#([\w-]+)|\[([\w-]+)(?:([*^$]?=)"([^"]*)")?\]/g;
      let m, used = 0;
      while ((m = re.exec(p)) !== null) {
        if (m.index !== used) throw new Error('selector not supported: ' + sel);
        used = re.lastIndex;
        if (m[1]) c.tag = m[1] === '*' ? null : m[1].toUpperCase();
        else if (m[2]) c.classes.push(m[2]);
        else if (m[3]) c.id = m[3];
        else c.attrs.push({ k: m[4], op: m[5] || null, v: m[6] });
        if (re.lastIndex === p.length) break;
      }
      if (used !== p.length) throw new Error('selector not supported: ' + sel);
      return c;
    });
  });
  CACHE.set(sel, groups);
  return groups;
}
function matchOne(el, c) {
  if (!el || el.nodeType !== 1) return false;
  if (c.tag && el.tagName !== c.tag) return false;
  if (c.id && el.id !== c.id) return false;
  const cls = el.className.split(/\s+/);
  for (const k of c.classes) if (cls.indexOf(k) < 0) return false;
  for (const a of c.attrs) {
    if (!el.hasAttribute(a.k)) return false;
    const v = el.getAttribute(a.k);
    if (a.op === '=' && v !== a.v) return false;
    if (a.op === '*=' && v.indexOf(a.v) < 0) return false;
    if (a.op === '^=' && v.indexOf(a.v) !== 0) return false;
  }
  return true;
}
function matchChain(el, chain) {
  if (!matchOne(el, chain[chain.length - 1])) return false;
  let i = chain.length - 2, n = el.parentNode;
  while (i >= 0 && n) { if (matchOne(n, chain[i])) i--; n = n.parentNode; }
  return i < 0;
}

// a small HTML parser for well-formed fixtures (comments dropped, quoted / bare attributes, void elements)
function parseInto(doc, parent, html) {
  const stack = [parent];
  const re = /<!--[\s\S]*?-->|<\/([a-zA-Z][\w-]*)\s*>|<([a-zA-Z][\w-]*)((?:\s+[^\s=>\/]+(?:\s*=\s*(?:"[^"]*"|'[^']*'|[^\s>]+))?)*)\s*(\/?)>|([^<]+)/g;
  let m;
  while ((m = re.exec(html)) !== null) {
    const top = stack[stack.length - 1];
    if (m[0].startsWith('<!--')) continue;
    if (m[1]) { const t = m[1].toUpperCase(); for (let i = stack.length - 1; i > 0; i--) if (stack[i].tagName === t) { stack.length = i; break; } continue; }
    if (m[2]) {
      const e = doc.createElement(m[2]);
      const ar = /([^\s=]+)(?:\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s>]+)))?/g; let a;
      while ((a = ar.exec(m[3] || '')) !== null) e.setAttribute(a[1], a[2] !== undefined ? a[2] : (a[3] !== undefined ? a[3] : (a[4] !== undefined ? a[4] : '')));
      top.appendChild(e);
      if (!m[4] && !VOID.has(m[2].toLowerCase())) stack.push(e);
      continue;
    }
    if (m[5] && m[5].trim()) { const t = new Node(3, doc); t.data = m[5]; top.appendChild(t); }
  }
}

function makeWindow(html, hash) {
  const doc = new Document();
  parseInto(doc, doc.body, html || '');
  const timers = [];
  const win = {
    document: doc,
    location: { hash: hash || '', assigned: null, assign(u) { this.assigned = u; } },
    _l: [],
    addEventListener(type, fn) { this._l.push({ type, fn }); },
    fire(type) { for (const l of this._l) if (l.type === type) l.fn({ type }); },
    setTimeout(fn) { timers.push(fn); return timers.length; },
    setInterval() { return 1; },
    runTimers() { while (timers.length) timers.shift()(); },
    MutationObserver: null,
    XMLHttpRequest: null,
  };
  return win;
}

module.exports = { Document, Element, Event, makeWindow, parseInto };
