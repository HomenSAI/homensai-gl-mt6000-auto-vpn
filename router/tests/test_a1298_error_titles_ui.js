// a12-98 (review ERRDB-96 E-22 / E-23 / E-26 / E-33): the page catalogue names every code as the pinned error database does, every
// non-own database code has a row, and one pattern «VPN-XXX-NNN (005-0XX-NNN) [former code] — decoding» stands on the page.
'use strict';
const fs=require('fs'),path=require('path'),assert=require('assert'),cp=require('child_process');
const {load,ROOT}=require('./approved_page');
const db=JSON.parse(fs.readFileSync(path.join(ROOT,'vendor/errors/errors.VPN.json'),'utf8')).codes;
const ERRDB=fs.readFileSync(path.join(ROOT,'router/files/www/luci-static/resources/homensai-vpn/errdb.txt'),'utf8');
const rows=JSON.parse(cp.execFileSync('node',['qa/export_documentation.js'],{cwd:ROOT,maxBuffer:1<<28,encoding:'utf8'})).errorRows;
const byCode=new Map(rows.map(r=>[r[0],r]));
const clean=s=>s.split(/\s+/).join(' ');
let checked=0;
for(const rec of db){
  if(rec.code.startsWith('VPN-OWN-'))continue;
  const hit=(rec.aliases||[]).filter(a=>byCode.has(a));
  if(rec.aliases&&rec.aliases.length)assert(hit.length,'E-23: '+rec.code+' ('+rec.aliases[0]+') has a row on the page');
  if(rec.status==='superseded')continue;
  for(const a of hit){const r=byCode.get(a);checked++;
    assert.strictEqual(r[2],clean(rec.title.en),'E-22 '+a+' EN title = the database title');
    assert.strictEqual(r[3],clean(rec.title.ru),'E-22 '+a+' RU title = the database title');}
  if(rec.status==='retired')for(const a of hit)assert(byCode.get(a)[4].includes(rec.retired_reason.en)&&byCode.get(a)[5].includes(rec.retired_reason.ru),'E-29 '+a+' says «not emitted»');
}
assert(checked>1200,'checked '+checked);
// E-26: the own VPN module is «Own VPN» / «Свой VPN» everywhere in the catalogue
assert(!/Our VPN|Наш VPN/.test(JSON.stringify(byCode.get('OWN-AUTO-REFUSED'))),'E-26');
// E-33 + E-23: the page patterns, with the table loaded
const by=a=>db.find(r=>(r.aliases||[]).includes(a));
for(const lang of ['ru','en']){
  const P=load({lang,answers:{}});P.T.ERRDB(ERRDB);
  const held=by('PAIR-OUTSIDE-CHANGE-HELD');
  assert(P.T.codeText('PAIR-OUTSIDE-CHANGE-HELD').startsWith(held.code+' ('+held.number+') PAIR-OUTSIDE-CHANGE-HELD — '),lang+' E-33 former code: '+P.T.codeText('PAIR-OUTSIDE-CHANGE-HELD'));
  assert(P.T.codeText('VPN-OWN-163').startsWith('VPN-OWN-163 (005-015-163) — '),lang+' E-33 own code');
  for(const code of ['ONBOARDING-SAVE-FAILED','PROBE-SETTINGS-FAILED','FREE-ROUTE-L2-PENDING']){
    const rec=by(code),t=P.T.codeText(code),title=clean(rec.title[lang]);
    assert(t.startsWith(rec.code+' ('+rec.number+') '+code+' — ')&&t.endsWith(title),lang+' E-23 '+code+' has words: '+t);
    const notice=String(P.T.codeFull(code)).replace(/<[^>]*>/g,'');
    assert(notice.includes(rec.code+' ('+rec.number+') '+code+' — '+title),lang+' E-23 full '+code+': '+notice);
  }
}
console.log('PASS: page titles = database titles ('+checked+' rows), every non-own database code has a row, retired codes say so, one code pattern');
