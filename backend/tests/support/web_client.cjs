// Minimal DOM/media adapter for deterministic controller races; not a rendering test.
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
function client({authMode = "legacy", signupEnabled = false} = {}) {
  let document;
  class Element {
    constructor(tag) { this.tagName = tag; this.children = []; this._value = ''; this._text = ''; this.className = ''; this.hidden = false; this.checked = false; this.disabled = false; }
    get value() { return this._value; }
    set value(value) { this._value = value; if (this.type === 'file' && value === '') this.files = []; }
    get textContent() { return this._text + this.children.map(n => n.textContent).join(''); }
    set textContent(value) { this._text = String(value); this.replaceChildren(); }
    get firstChild() { return this.children[0] || null; }
    get nextSibling() { const siblings = this.parentElement?.children || []; return siblings[siblings.indexOf(this) + 1] || null; }
    get options() { return this.children; }
    get classList() { return {add: name => this.classList.toggle(name, true), remove: name => this.classList.toggle(name, false), toggle: (name, on) => {
      const names = new Set(this.className.split(' ').filter(Boolean));
      if (on === undefined ? !names.has(name) : on) names.add(name); else names.delete(name);
      this.className = [...names].join(' ');
    }}; }
    append(...nodes) { for (const node of nodes) this.insertBefore(node, null); }
    insertBefore(node, before) { node.remove(); const i = before ? this.children.indexOf(before) : this.children.length; this.children.splice(i, 0, node); node.parentElement = this; }
    replaceChildren(...nodes) { for (const node of this.children) node.parentElement = null; this.children = []; this.append(...nodes); }
    remove() { if (this.parentElement) { const p = this.parentElement; p.children.splice(p.children.indexOf(this), 1); this.parentElement = null; } }
    setAttribute(name, value) { this[name] = String(value); }
    removeAttribute(name) { delete this[name]; }
    focus() { document.activeElement = this; }
    scrollIntoView() {}
    showModal() { this.open = true; }
    close() { this.open = false; }
  }
  const elements = new Map(), spoken = [], calls = [], revoked = [], listeners = {}, intervals = [];
  let wall = Date.now(), monotonic = 0, cancellations = 0;
  class ClockDate extends Date { constructor(...args) {super(...(args.length ? args : [wall]));} static now() {return wall;} }
  const get = id => { if (!elements.has(id)) { const node=new Element('div'); if (id==='image-file') {node.type='file';node.files=[];} elements.set(id,node); } return elements.get(id); };
  const speech = {cancel() {cancellations++;}, getVoices: () => [], speak: value => spoken.push(value)};
  document = {getElementById: get, createElement: tag => new Element(tag), documentElement: new Element('html'), body: new Element('body'),
    createDocumentFragment: () => new Element('fragment'), addEventListener(name, fn) {listeners[name] = fn;}, hidden: false};
  const location = {pathname: '/app', hash: ''}; let blobCount = 0;
  const context = vm.createContext({
    document, window: {speechSynthesis: speech, addEventListener(name, fn) {listeners[name] = fn;}, scrollTo() {}}, speechSynthesis: speech,
    SpeechSynthesisUtterance: class {constructor(text) {this.text = text;}},
    location, history: {replaceState(_state, _title, hash) {location.hash = hash;}},
    crypto: require('node:crypto').webcrypto, AbortController, FormData, Blob, URL: {createObjectURL: () => 'blob:test-' + ++blobCount, revokeObjectURL: url => revoked.push(url)}, Date: ClockDate,
    performance: {now: () => monotonic},
    setInterval(fn, ms) {intervals.push({fn, ms});}, clearTimeout() {}, setTimeout() {}, navigator: {},
    fetch: async (url, options) => {
      if (url === '/auth/mode') return {ok: true, status: 200, json: async () => ({mode: authMode, signup_enabled: signupEnabled})};
      calls.push({url, options}); return {ok: true, status: 200, json: async () => ({text: 'Réponse enregistrée.', expires_at: '2099-01-01T00:00:00Z'}), blob: async () => new Blob(['image'])}; },
  });
  get('language').value = 'en'; get('mode').value = 'describe'; get('role').value = 'publisher';
  get('auto-speak').checked = true; get('mode').parentElement = new Element('label');
  for (const code of ['en', 'fr']) {const option = new Element('option'); option.value = code; get('language').append(option);}
  vm.runInContext(fs.readFileSync(path.join(__dirname, '../../web/app.js'), 'utf8') +
    '\nglobalThis.hooks = {state, controls, showView, showMemory, renderQuestions, renderFrames, selectFrame, readQuestion, clearMemory, ask, start, revoke, permission, record, stopStream, poll, expireMemory, syncClock, retentionNow, renderCandidates, showInference, pollStatus, uploadImage, showImageResult};', context);
  const hooks = context.hooks;
  Object.assign(hooks.state, {allowed: true, session: 'session-1', token: 'test'}); hooks.controls();
  return {context, ...hooks, get, spoken, calls, revoked, listeners, document, intervals,
    advance(ms) {wall += ms; monotonic += ms;}, shiftWall(ms) {wall += ms;}, cancellations: () => cancellations};
}
module.exports = {client};
