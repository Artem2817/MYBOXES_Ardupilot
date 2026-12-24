const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const site = path.resolve(__dirname, '../../../site/firmware-download');
const data = JSON.parse(fs.readFileSync(path.join(site, 'history-index.json'), 'utf8'));
class Element {
  constructor() { this.children = []; this.listeners = {}; this.value = ''; this.checked = false; this.hidden = true; }
  append(...children) { this.children.push(...children); }
  replaceChildren() { this.children = []; }
  addEventListener(name, handler) { this.listeners[name] = handler; }
}
const selectors = ['show-history', 'history-panel', 'history-platform', 'history-board', 'history-search', 'history-list', 'history-status'];
const nodes = Object.fromEntries(selectors.map(id => ['#' + id, new Element()]));
nodes['#history-platform'].value = nodes['#history-board'].value = 'all';
let requests = 0;
vm.runInNewContext(fs.readFileSync(path.join(site, 'history-panel.js'), 'utf8'), {
  document: {querySelector: selector => { assert.ok(nodes[selector]); return nodes[selector]; }, createElement: () => new Element()},
  fetch: async url => { assert.equal(url, 'history-index.json'); requests++; return {ok: true, json: async () => structuredClone(data)}; }
});
(async () => {
  assert.equal(requests, 0);
  nodes['#show-history'].checked = true;
  await nodes['#show-history'].listeners.change();
  assert.equal(requests, 1);
  assert.equal(nodes['#history-list'].children.length, 75);
  nodes['#history-board'].value = 'pro';
  nodes['#history-board'].listeners.change();
  assert.equal(nodes['#history-list'].children.length, data.releases.filter(r => r.board === 'pro').length);
  nodes['#history-board'].value = 'mini-v2-vib';
  nodes['#history-platform'].value = 'inav10';
  nodes['#history-search'].value = 'r22';
  nodes['#history-search'].listeners.input();
  assert.equal(nodes['#history-list'].children.length, 1);
  nodes['#show-history'].checked = false;
  await nodes['#show-history'].listeners.change();
  assert.equal(nodes['#history-panel'].hidden, true);
  assert.equal(requests, 1);
  console.log('History lazy loading, independent filters and toggle: passed');
})().catch(error => { console.error(error); process.exitCode = 1; });
