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
  for (const card of nodes['#history-list'].children) {
    assert.equal(card.children[3].textContent, 'Что изменилось');
    assert.ok(card.children[4].textContent.length > 100);
    assert.match(card.children[5].textContent, /^Исходный коммит/);
  }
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

const notes = require(path.join(site, 'technical-notes.js'));
const registry = JSON.parse(fs.readFileSync(path.join(site, 'release-registry.json'), 'utf8'));
const annotations = JSON.parse(fs.readFileSync(path.join(site, 'technical-notes.json'), 'utf8'));
(async () => {
  await notes.load(async url => {
    assert.equal(url, 'technical-notes.json');
    return {ok: true, json: async () => annotations};
  });
  for (const row of registry.variants) {
    const text = notes.summary(row);
    assert.ok(text.length > 100);
    for (const status of ['DEV', 'BETA', 'STABLE']) {
      assert.equal(notes.summary({...row, status, channel: status.toLowerCase()}), text);
    }
    assert.equal(notes.summary({...row, id: 'wrong-board'}), '');
    assert.equal(notes.summary({...row, content_sha256: '0'.repeat(64)}), '');
    assert.equal(notes.summary({...row, source_commit: '0'.repeat(40)}), '');
  }
  console.log('Developer notes: 10 exact identities, digest guard and status independence passed');
})().catch(error => { console.error(error); process.exitCode = 1; });
