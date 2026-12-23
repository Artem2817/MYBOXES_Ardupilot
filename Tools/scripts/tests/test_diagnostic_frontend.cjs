const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const site = path.resolve(__dirname, '../../../site/firmware-download');
const script = fs.readFileSync(path.join(site, 'diagnostic-page.js'), 'utf8');
const index = JSON.parse(fs.readFileSync(path.join(site, 'diagnostic-index.json'), 'utf8'));
async function run(body, fail=false) {
  const nodes = {};
  await vm.runInNewContext(script, {
    fetch: async () => { if(fail) throw Error('offline'); return {ok:true,json:async()=>body}; },
    document: {querySelector: selector => nodes[selector] ||= {href:'fallback',textContent:''}}
  });
  return nodes;
}
(async () => {
  const nodes = await run(index);
  assert.equal(nodes['#diag-tester-link'].href, index.tester.file);
  assert.equal(nodes['#diag-exe-link'].href, index.windows_exe);
  assert.equal(nodes['#diag-bundle-link'].href, index.bundle.file);
  for(const row of index.profiles) assert.equal(nodes['[data-diag-profile="'+row.profile+'"]'].href,row.file);
  assert.match(nodes['#diag-versions'].textContent,/ПК 0.3.20.*тестер Mini 1.2 0.3.13.*Mini 1.2 0.3.13/);
  assert.deepEqual(await run(index,true),{});
  for(const mutate of [x=>delete x.tester,x=>x.profiles[0].file=x.tester.file,
                      x=>x.profiles.push(structuredClone(x.profiles[0])),x=>x.tester.sha256='',
                      x=>x.profiles[0].bootloader_included=false,x=>x.source_commit='',
                      x=>x.bundle.file='https://example.com/wrong.zip',x=>x.schema=2]) {
    const wrong=structuredClone(index); mutate(wrong);
    assert.deepEqual(await run(wrong),{}); // no partial role/profile updates
  }
  console.log('Diagnostic role separation, checksums and offline fallback: passed');
})().catch(error=>{console.error(error);process.exitCode=1;});
