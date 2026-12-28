// A tiny DOM, just enough to load index.html, run its scripts and click through the guided demo in node.
// No dependencies (node 22). Used by tests/page.test.mjs.
'use strict';
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const VOID = new Set(['br', 'input', 'img', 'meta', 'link', 'hr', 'source', 'wbr', 'col']);
const RAW = new Set(['script', 'style']);
const ENT = { amp: '&', lt: '<', gt: '>', quot: '"', '#39': "'", nbsp: '\u00a0', rarr: '→', middot: '·' };
const decode = s => s.replace(/&(#x?[0-9a-f]+|\w+);/gi, (m, e) => {
  if (ENT[e] !== undefined) return ENT[e];
  if (e[0] === '#') return String.fromCodePoint(e[1] === 'x' ? parseInt(e.slice(2), 16) : parseInt(e.slice(1), 10));
  return m;
});

class Ev { constructor(type, o = {}) { this.type = type; this.bubbles = !!o.bubbles; this.cancelable = !!o.cancelable; this.defaultPrevented = false; this.key = o.key; } preventDefault() { this.defaultPrevented = true; } stopPropagation() { this._stop = true; } }

class Node {
  constructor(tag, doc) { this.tagName = tag ? tag.toUpperCase() : '#text'; this.attrs = {}; this.children = []; this.parentNode = null; this.ownerDocument = doc; this._l = {}; this.style = {}; this._text = ''; this._value = undefined; }
  get nodeType() { return this.tagName === '#text' ? 3 : 1; }
  get parentElement() { return this.parentNode && this.parentNode.tagName !== '#DOC' ? this.parentNode : null; }
  get id() { return this.attrs.id || ''; } set id(v) { this.attrs.id = v; }
  get className() { return this.attrs.class || ''; } set className(v) { this.attrs.class = v; }
  get classList() {
    const el = this, get = () => (el.attrs.class || '').split(/\s+/).filter(Boolean), set = a => { el.attrs.class = a.join(' '); };
    return { add: (...c) => set([...new Set([...get(), ...c])]), remove: (...c) => set(get().filter(x => !c.includes(x))), contains: c => get().includes(c),
      toggle: (c, f) => { const has = get().includes(c), on = f === undefined ? !has : !!f; if (on && !has) set([...get(), c]); if (!on && has) set(get().filter(x => x !== c)); return on; } };
  }
  get dataset() {
    const el = this;
    return new Proxy({}, { get: (_, k) => el.attrs['data-' + String(k).replace(/[A-Z]/g, m => '-' + m.toLowerCase())], set: (_, k, v) => { el.attrs['data-' + String(k)] = String(v); return true; } });
  }
  getAttribute(k) { return this.attrs[k] ?? null; } setAttribute(k, v) { this.attrs[k] = String(v); } removeAttribute(k) { delete this.attrs[k]; } hasAttribute(k) { return k in this.attrs; }
  get hidden() { return 'hidden' in this.attrs; } set hidden(v) { if (v) this.attrs.hidden = ''; else delete this.attrs.hidden; }
  get disabled() { return 'disabled' in this.attrs; } set disabled(v) { if (v) this.attrs.disabled = ''; else delete this.attrs.disabled; }
  get checked() { return 'checked' in this.attrs; } set checked(v) { if (v) this.attrs.checked = ''; else delete this.attrs.checked; }
  get options() { return this.querySelectorAll('option'); }
  get selectedIndex() { const o = this.options; const i = o.findIndex(x => 'selected' in x.attrs); return i < 0 ? (o.length ? 0 : -1) : i; }
  set selectedIndex(i) { this.options.forEach((o, k) => { if (k === i) o.attrs.selected = ''; else delete o.attrs.selected; }); }
  get value() {
    if (this.tagName === 'SELECT') { const o = this.options[this.selectedIndex]; return o ? o.value : ''; }
    if (this.tagName === 'OPTION') return this.attrs.value ?? this.textContent;
    if (this.tagName === 'TEXTAREA') return this._value ?? this.textContent;
    return this._value ?? this.attrs.value ?? '';
  }
  set value(v) { if (this.tagName === 'SELECT') { const i = this.options.findIndex(o => o.value === String(v)); this.selectedIndex = i; } else this._value = String(v); }
  get textContent() { return this.tagName === '#text' ? this._text : this.children.map(c => c.textContent).join(''); }
  set textContent(v) { this.children = []; if (v !== '' && v != null) { const t = new Node(null, this.ownerDocument); t._text = String(v); this.appendChild(t); } }
  get innerText() { return this.textContent; } set innerText(v) { this.textContent = v; }
  get innerHTML() { return this.children.map(c => c.outerHTML).join(''); }
  set innerHTML(html) { this.children = []; parseInto(this, String(html), this.ownerDocument); }
  get outerHTML() {
    if (this.tagName === '#text') return this._text.replace(/&/g, '&amp;').replace(/</g, '&lt;');
    const t = this.tagName.toLowerCase(), a = Object.entries(this.attrs).map(([k, v]) => ` ${k}="${String(v).replace(/"/g, '&quot;')}"`).join('');
    return VOID.has(t) ? `<${t}${a}>` : `<${t}${a}>${this.innerHTML}</${t}>`;
  }
  get firstElementChild() { return this.children.find(c => c.nodeType === 1) || null; }
  get lastElementChild() { const e = this.children.filter(c => c.nodeType === 1); return e[e.length - 1] || null; }
  get childElementCount() { return this.children.filter(c => c.nodeType === 1).length; }
  get nextElementSibling() { const s = this.parentNode ? this.parentNode.children.filter(c => c.nodeType === 1) : []; return s[s.indexOf(this) + 1] || null; }
  appendChild(c) { if (c.parentNode) c.remove(); c.parentNode = this; this.children.push(c); return c; }
  append(...cs) { cs.forEach(c => this.appendChild(typeof c === 'string' ? Object.assign(new Node(null, this.ownerDocument), { _text: c }) : c)); }
  prepend(c) { if (c.parentNode) c.remove(); c.parentNode = this; this.children.unshift(c); }
  insertBefore(c, ref) { if (!ref) return this.appendChild(c); if (c.parentNode) c.remove(); c.parentNode = this; this.children.splice(this.children.indexOf(ref), 0, c); return c; }
  after(c) { const p = this.parentNode; if (c.parentNode) c.remove(); c.parentNode = p; p.children.splice(p.children.indexOf(this) + 1, 0, c); }
  before(c) { const p = this.parentNode; if (c.parentNode) c.remove(); c.parentNode = p; p.children.splice(p.children.indexOf(this), 0, c); }
  insertAdjacentHTML(pos, html) { const tmp = new Node('div', this.ownerDocument); tmp.innerHTML = html; const kids = [...tmp.children]; if (pos === 'beforeend') kids.forEach(k => this.appendChild(k)); else if (pos === 'afterbegin') kids.reverse().forEach(k => this.prepend(k)); else if (pos === 'afterend') kids.reverse().forEach(k => this.after(k)); else kids.forEach(k => this.before(k)); }
  remove() { if (this.parentNode) { const p = this.parentNode; p.children.splice(p.children.indexOf(this), 1); this.parentNode = null; } }
  replaceChildren(...cs) { this.children = []; this.append(...cs); }
  contains(n) { for (let x = n; x; x = x.parentNode) if (x === this) return true; return false; }
  closest(sel) { for (let x = this; x && x.nodeType === 1; x = x.parentNode) if (matches(x, sel)) return x; return null; }
  matches(sel) { return matches(this, sel); }
  addEventListener(t, f) { (this._l[t] = this._l[t] || []).push(f); }
  removeEventListener(t, f) { this._l[t] = (this._l[t] || []).filter(x => x !== f); }
  dispatchEvent(e) {
    if (!e.target) e.target = this;
    e.currentTarget = this;
    for (const f of [...(this._l[e.type] || [])]) { try { f.call(this, e); } catch (err) { this.ownerDocument._errors.push(err); } }
    if (e.bubbles && !e._stop && this.parentNode) this.parentNode.dispatchEvent(e);
    else if (e.bubbles && !e._stop && this.ownerDocument && this !== this.ownerDocument) this.ownerDocument.dispatchEvent(e);
    return !e.defaultPrevented;
  }
  click() {
    if (this.disabled) return;
    const e = new Ev('click', { bubbles: true, cancelable: true }); this.dispatchEvent(e);
    if (!e.defaultPrevented && this.tagName === 'BUTTON' && (this.attrs.type || 'submit') === 'submit') { const f = this.closest('form'); if (f) f.requestSubmit(); }
  }
  requestSubmit() { this.dispatchEvent(new Ev('submit', { bubbles: true, cancelable: true })); }
  focus() {} blur() {} scrollIntoView() {} scrollTo() {} select() {}
  getBoundingClientRect() { return { top: 100, bottom: 200, left: 0, right: 100, width: 100, height: 100 }; }
  get offsetHeight() { return 100; } get scrollHeight() { return 100; } set scrollTop(v) {} get scrollTop() { return 0; }
  querySelectorAll(sel) { const out = []; const walk = n => { for (const c of n.children) if (c.nodeType === 1) { if (matches(c, sel, this)) out.push(c); walk(c); } }; walk(this); return out; }
  querySelector(sel) { return this.querySelectorAll(sel)[0] || null; }
  getElementsByTagName(t) { return this.querySelectorAll(t); }
}

// selectors: comma lists, descendant (space) and child (>) combinators, tag, #id, .class, [a], [a="v"], [a^="v"], :first-child, :checked, :not(x)
function splitTop(s, ch) { const out = []; let d = 0, q = null, cur = ''; for (const c of s) { if (q) { if (c === q) q = null; } else if (c === '"' || c === "'") q = c; else if (c === '[' || c === '(') d++; else if (c === ']' || c === ')') d--; if (c === ch && !d && !q) { out.push(cur); cur = ''; } else cur += c; } out.push(cur); return out.map(x => x.trim()).filter(Boolean); }
function compound(el, s) {
  const re = /^(\*|[a-zA-Z][\w-]*)|#([\w-]+)|\.([\w-]+)|\[([\w-]+)(?:([\^$*]?=)"?([^"\]]*)"?)?\]|:not\(([^)]+)\)|:(first-child|last-child|checked)/g;
  let m, used = 0;
  while ((m = re.exec(s))) {
    used += m[0].length;
    if (m[1] && m[1] !== '*' && el.tagName !== m[1].toUpperCase()) return false;
    if (m[2] && el.attrs.id !== m[2]) return false;
    if (m[3] && !el.classList.contains(m[3])) return false;
    if (m[4]) { const v = el.attrs[m[4]]; if (v === undefined) return false; if (m[5] === '=' && v !== m[6]) return false; if (m[5] === '^=' && !v.startsWith(m[6])) return false; if (m[5] === '*=' && !v.includes(m[6])) return false; }
    if (m[7] && matches(el, m[7])) return false;
    if (m[8] === 'first-child' && el.parentNode && el.parentNode.children.filter(c => c.nodeType === 1)[0] !== el) return false;
    if (m[8] === 'last-child' && el.parentNode && el.parentNode.lastElementChild !== el) return false;
    if (m[8] === 'checked' && !el.checked) return false;
  }
  if (used !== s.length) throw new Error('selector not supported by shim: ' + s);
  return true;
}
function matches(el, sel, root) {
  return splitTop(sel, ',').some(one => {
    const toks = one.replace(/\s*>\s*/g, ' > ').split(/\s+/);
    const parts = []; for (let i = 0; i < toks.length; i++) { if (toks[i] === '>') { parts.push({ child: true, s: toks[++i] }); } else parts.push({ child: false, s: toks[i] }); }
    const test = (node, i) => {
      if (!compound(node, parts[i].s)) return false;
      if (i === 0) return true;
      if (parts[i].child) { const p = node.parentNode; return p && p.nodeType === 1 && (!root || root.contains(p)) && test(p, i - 1); }
      for (let p = node.parentNode; p && p.nodeType === 1; p = p.parentNode) { if (root && !root.contains(p)) break; if (test(p, i - 1)) return true; }
      return false;
    };
    return test(el, parts.length - 1);
  });
}

function parseInto(parent, html, doc) {
  const stack = [parent]; let i = 0;
  const top = () => stack[stack.length - 1];
  const text = s => { if (!s) return; const t = new Node(null, doc); t._text = decode(s); top().appendChild(t); };
  while (i < html.length) {
    const lt = html.indexOf('<', i);
    if (lt < 0) { text(html.slice(i)); break; }
    text(html.slice(i, lt));
    if (html.startsWith('<!--', lt)) { i = html.indexOf('-->', lt) + 3; continue; }
    if (html[lt + 1] === '!') { i = html.indexOf('>', lt) + 1; continue; }
    if (html[lt + 1] === '/') { const gt = html.indexOf('>', lt); const tag = html.slice(lt + 2, gt).trim().toUpperCase(); for (let k = stack.length - 1; k > 0; k--) if (stack[k].tagName === tag) { stack.length = k; break; } i = gt + 1; continue; }
    const m = /^<([a-zA-Z][\w-]*)((?:\s+[^\s=>\/]+(?:\s*=\s*(?:"[^"]*"|'[^']*'|[^\s>]+))?)*)\s*(\/?)>/.exec(html.slice(lt));
    if (!m) { text('<'); i = lt + 1; continue; }
    const el = new Node(m[1].toLowerCase(), doc);
    m[2].replace(/([^\s=>\/]+)(?:\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s>]+)))?/g, (_, k, a, b, c) => { el.attrs[k.toLowerCase()] = decode(a ?? b ?? c ?? ''); });
    top().appendChild(el); i = lt + m[0].length;
    const tag = m[1].toLowerCase();
    if (RAW.has(tag)) { const end = html.toLowerCase().indexOf(`</${tag}>`, i); const t = new Node(null, doc); t._text = html.slice(i, end); el.appendChild(t); i = end + tag.length + 3; continue; }
    if (!VOID.has(tag) && !m[3]) stack.push(el);
  }
}

function loadPage(dir, file = 'index.html') {
  const html = fs.readFileSync(path.join(dir, file), 'utf8');
  const doc = new Node('#doc', null); doc.tagName = '#DOC'; doc.ownerDocument = doc; doc._errors = [];
  parseInto(doc, html, doc);
  doc.documentElement = doc.querySelector('html'); doc.body = doc.querySelector('body'); doc.head = doc.querySelector('head');
  doc.createElement = t => new Node(t, doc);
  doc.createTextNode = s => Object.assign(new Node(null, doc), { _text: s });
  doc.getElementById = id => doc.querySelector('#' + id);
  doc.readyState = 'complete';
  const logs = [];
  const win = {
    document: doc, console: { log: (...a) => logs.push(a.join(' ')), warn: (...a) => logs.push(a.join(' ')), error: (...a) => { logs.push('ERROR ' + a.join(' ')); doc._errors.push(a[0]); } },
    matchMedia: () => ({ matches: true, addEventListener() {} }), innerHeight: 900, innerWidth: 1200,
    setTimeout, clearTimeout, setInterval, clearInterval, Promise, Date, Math, JSON, Intl, Event: Ev, CustomEvent: Ev, KeyboardEvent: Ev,
    navigator: { clipboard: { writeText: async () => {} }, language: 'en-US' }, location: { hash: '', href: 'file:///index.html', search: '' }, history: { replaceState() {} },
    requestAnimationFrame: f => setTimeout(f, 0), getComputedStyle: () => ({ getPropertyValue: () => '' }), localStorage: { getItem: () => null, setItem() {} },
    TextEncoder, crypto: globalThis.crypto, URL, Blob: class {}, fetch: async () => { throw new Error('no network in tests'); },
    addEventListener: (t, f) => doc.addEventListener(t, f), removeEventListener() {}, scrollTo() {}, alert() {},
  };
  win.window = win; win.self = win; win.globalThis = win;
  const ctx = vm.createContext(win);
  for (const s of doc.querySelectorAll('script')) {
    const src = s.attrs.src, code = src ? fs.readFileSync(path.join(dir, src), 'utf8') : s.textContent;
    try { vm.runInContext(code, ctx, { filename: src || 'inline-script' }); } catch (e) { doc._errors.push(e); }
  }
  return { doc, win, logs, errors: doc._errors };
}

module.exports = { loadPage };
