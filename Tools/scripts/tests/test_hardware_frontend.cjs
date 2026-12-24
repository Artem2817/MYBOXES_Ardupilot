const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const site = path.resolve(__dirname, '../../../site/firmware-download');

class Element {
  constructor(tag = '') { this.tag = tag; this.textContent = ''; this.children = []; this.listeners = {}; }
  append(...nodes) { this.children.push(...nodes); }
  replaceChildren(...nodes) { this.children = nodes; }
  addEventListener(name, callback) { this.listeners[name] = callback; }
  text() { return this.textContent + this.children.map(child => child.text()).join(' '); }
}

(async () => {
  const selector = new Element('select'), content = new Element('div'), listeners = {};
  const document = {
    getElementById: id => id === 'reference-board' ? selector : content,
    createElement: tag => new Element(tag),
    createTextNode: text => Object.assign(new Element(), { textContent: text }),
    addEventListener: (name, callback) => { listeners[name] = callback; },
  };
  const script = fs.readFileSync(path.join(site, 'hardware-reference.js'), 'utf8');
  vm.runInNewContext(script, {
    document, URLSearchParams, location: { search: '?board=mini-v2' },
    fetch: async url => ({ ok: true, json: async () => JSON.parse(fs.readFileSync(path.join(site, url), 'utf8')) }),
  });
  const select = async (firmware, revision, version = '4.7.1', board = 'mini-v2', generation = null) => {
    listeners['mybox:selection']({ detail: {
      board, firmware, line: version.startsWith('10.') ? '10' : '9', capabilities: {},
      release: { board, firmware, version, revision, generation, tag: `${firmware}-${board}-${version}-${revision}` },
    } });
    await new Promise(setImmediate);
    return content.text();
  };
  assert.match(await select('ardupilot', 3), /SERIAL6.*MAVLink2/);
  assert.match(content.text(), /BRD_HEAT_TARG=40/);
  // Identical capabilities must still refresh when the selected revision changes.
  assert.doesNotMatch(await select('ardupilot', 2), /BRD_HEAT_TARG=40|SERIAL6.*MAVLink2/);
  assert.match(await select('ardupilot', 2, '4.7.1', 'mini'), /MYBOX-V1/);
  assert.doesNotMatch(content.text(), /BRD_HEAT_TARG/);
  assert.match(await select('inav', 20, '9.1.0'), /mybox_heater_target.*40/);
  assert.doesNotMatch(await select('inav', 15, '9.1.0'), /mybox_heater_target.*40/);
  assert.match(await select('inav', 22, '10.0.0', 'mini-v2-vib'), /ICM-42670-P/);
  assert.match(await select('ardupilot',1,'4.7.1','mini-v2-vib','20261224'), /изолированный ICM-45686/);
  assert.match(content.text(), /ICM-45686, первичная на модуле, SPI1, CS PA4/);
  assert.match(content.text(), /ICM-42670, резервная снизу основной платы, SPI2, CS PB12/);
  assert.match(content.text(), /R20/);
  console.log('Hardware help follows the selected board, firmware and release revision: passed');
})().catch(error => { console.error(error); process.exitCode = 1; });
