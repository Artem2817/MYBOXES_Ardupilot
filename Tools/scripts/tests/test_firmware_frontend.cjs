const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const path = require("node:path");
const site = process.env.MYBOX_SITE_SOURCE || path.resolve(__dirname,"../../../site/firmware-download");
const model = require(path.join(site,"catalog-model.js"));
const ctx = { AbortSignal }; vm.createContext(ctx);
vm.runInContext(fs.readFileSync(path.join(site,"live-catalog.js"),"utf8")+"\nthis.subject=liveCatalog;",ctx);
const live = ctx.subject;
const r = (major,rev,channel="dev",board="mini-v2-vib") => ({firmware:"inav",version:major===9?"9.1.0":"10.0.0",
  revision:rev,channel,board,tag:major+"-"+rev+"-"+channel});
const catalog={releases:[r(10,18),r(9,16),r(9,15,"dev"),r(9,15,"stable")]};
assert.equal(model.selectionFromUrl("?firmware=inav").channel,"all");
assert.equal(model.selectionFromUrl("?firmware=inav").line,"9");
assert.equal(model.selectionFromUrl("?firmware=inav&line=10").channel,"all");
assert.equal(model.selectionFromUrl("?firmware=inav&channel=stable").channel,"stable");
const releasePolicy=JSON.parse(fs.readFileSync(path.join(site,"release-policy.json"),"utf8"));
const currentMatrix={...releasePolicy,releases:[]};
for(const [major,board,rev,channel] of [
  [9,"mini",15,"stable"],[9,"mini",17,"dev"],[10,"mini",17,"dev"],[10,"mini",19,"dev"],
  [9,"mini-v2",18,"dev"],[9,"mini-v2-vib",18,"dev"],[10,"mini-v2",20,"dev"],[10,"mini-v2-vib",20,"dev"]]){
  const row=r(major,rev,channel,board);
  row.tag="myboxh743-"+board+"-"+row.version+"-r"+rev+(channel==="stable"?"":"-"+channel);
  currentMatrix.releases.push(row);
}
for(const [line,board,expected] of [
  ["9","mini",15],["10","mini",17],["9","mini-v2",18],["9","mini-v2-vib",18],
  ["10","mini-v2",20],["10","mini-v2-vib",20]]){
  const selected=model.selectionFromUrl("?firmware=inav&line="+line+"&board="+board);
  assert.equal(model.candidates(currentMatrix,selected)[0].revision,expected);
}
const nine={firmware:"inav",board:"mini-v2-vib",line:"9",channel:"all",version:"latest"};
assert.deepEqual(model.candidates(catalog,nine).map(r=>r.revision),[16,15,15]);
assert.equal(model.candidates(catalog,{...nine,line:"10",channel:"stable"}).length,0);
assert.equal(model.candidates(catalog,{...nine,channel:"stable"})[0].revision,15);
assert.equal(model.capabilities(r(9,16)).can,false);
assert.equal(model.capabilities(r(10,18)).can,true);
assert.equal(model.capabilities(r(10,18)).imuReserve,true);
assert.equal(model.capabilities(r(10,18,"dev","mini-v2")).imuReserve,false);
assert.equal(model.capabilities(r(9,9)).dshot,false);
assert.equal(model.capabilities(r(9,14)).escTelemetry,true);
const selection={...nine,version:"myboxh743-mini-v2-vib-9.1.0-r16-dev"};
assert.equal(model.selectionFromUrl("?"+model.urlParams(selection)).version,selection.version);
assert.equal(model.selectionFromUrl("?firmware=inav&version=myboxh743-mini-10.0.0-r17-dev").line,"10");
assert.equal(model.selectionFromUrl("?firmware=inav&board=pro").board,"mini-v2");
function raw(rev=18){
  const tag="myboxh743-mini-v2-vib-10.0.0-r"+rev+"-dev";
  return {tag_name:tag,html_url:"https://github.com/example/repo/releases/tag/"+tag,assets:[
    "inav_10.0.0_MYBOXH743MINIV2VIB_BENCH.hex","manifest.json","SHA256SUMS.txt"
  ].map(name=>({name,browser_download_url:"https://example.com/"+name}))};
}
(async()=>{
  const old=live.normalize(raw(17),"inav");
  const current=live.normalize(raw(),"inav");
  assert.equal(live.normalize({...raw(),draft:true},"inav"),null);
  assert.equal(live.normalize({...raw(),assets:[]},"inav"),null);
  const partial=await live.refresh({releases:[old]},async url=>{
    if(url.includes("MYBOXES_Ardupilot"))throw Error("offline");
    return {ok:true,json:async()=>url.includes("/git/matching-refs/")?[]:[raw()]};
  });
  assert.equal(partial.releases.length,1);
  assert.equal(partial.releases[0].tag,current.tag); // withdrawn releases do not linger
  assert.deepEqual(Array.from(partial.live_refresh.failed),["ardupilot"]);
  assert.equal(await live.refresh({releases:[old]},async()=>{throw Error("offline");}),null);
  let pages=0;
  const paged=await live.refresh({releases:[]},async url=>{
    if(url.includes("MYBOXES_Ardupilot"))return {ok:true,json:async()=>[]};
    if(url.includes("/git/matching-refs/"))return {ok:true,json:async()=>[]};
    pages++;
    return {ok:true,json:async()=>url.endsWith("page=1")?Array.from({length:100},(_,i)=>raw(i+1)):[raw(101)]};
  });
  assert.equal(pages,2);assert.equal(paged.releases.length,101);
  const missing=raw(19);
  const recovered=await live.refresh({releases:[]},async url=>{
    if(url.includes("MYBOXES_Ardupilot"))return {ok:true,json:async()=>[]};
    if(url.includes("/git/matching-refs/"))return {ok:true,json:async()=>[
      {ref:"refs/tags/"+raw().tag_name},{ref:"refs/tags/"+missing.tag_name},
      {ref:"refs/tags/myboxh743-mini-9.1.0-r99-dev"},{ref:"refs/tags/unrelated"}]};
    if(url.includes("/releases/tags/myboxh743-mini-9.1.0-r99"))return {ok:false,status:404};
    if(url.includes("/releases/tags/"))return {ok:true,json:async()=>missing};
    return {ok:true,json:async()=>[raw()]};
  });
  assert.equal(recovered.releases.length,2);
  assert.equal(recovered.releases[0].revision,19);
  const duplicate=raw(19);
  const filtered=await live.refresh({releases:[],archived_releases:[{firmware:"inav",tag:duplicate.tag_name}]},async url=>{
    if(url.includes("MYBOXES_Ardupilot")||url.includes("/git/matching-refs/"))return {ok:true,json:async()=>[]};
    return {ok:true,json:async()=>[raw(),duplicate]};
  });
  assert.equal(filtered.releases.length,1);
  assert.equal(filtered.releases[0].revision,18);
  console.log("Frontend selection, compatibility, permanent links, pagination and offline fallback: passed");
})().catch(e=>{console.error(e);process.exitCode=1;});

const variants = {generation:"20261224", releases:[
 {firmware:"ardupilot",board:"mini-v2",vehicle:"copter",version:"4.7.1",revision:1,channel:"dev",tag:"dev1"},
 {firmware:"ardupilot",board:"mini-v2",vehicle:"plane",version:"4.7.1",revision:1,channel:"beta",tag:"dev1"}
]};
assert.equal(model.candidates(variants,{firmware:"ardupilot",board:"mini-v2",vehicle:"copter",channel:"all"}).length,1);
assert.equal(model.candidates(variants,{firmware:"ardupilot",board:"mini-v2",vehicle:"copter",channel:"beta"}).length,0);
(async()=>{
 let requested;
 const refreshed=await live.refresh(variants,async url=>{requested=url;return {ok:true,json:async()=>({...variants,registry_schema:1})};});
 assert.equal(requested,"firmware-index.json");
 assert.equal(refreshed.generation,"20261224");
})().catch(error=>{console.error(error);process.exitCode=1;});
const statusNotes = require(path.join(site, 'release-notes.js'));
for (const status of ['DEV', 'BETA', 'STABLE']) {
  assert.equal(model.displayBuild({generation:'20261224', index:1, status}), status + ' 1.0.0');
  assert.equal(model.displayBuild({build_version:'1.0.1', status}), status + ' 1.0.1');
}
assert.ok(model.compare({version:'9.1.0',build_version:'1.0.1'}, {version:'9.1.0',build_version:'1.0.0'}) < 0);
for (const channel of ['beta', 'stable']) {
  const summary = statusNotes.summary({generation:'20261224', channel, notes:'DEV 1 — новая сборка, идёт проверка.'});
  assert.doesNotMatch(summary, /DEV|идёт проверка|новая сборка/i);
}
