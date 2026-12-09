// HomenS.AI Auto VPN · © 2026 Serhii Khomenko · https://homensai.com/
// a12-111 (owner 01.12.2026): «База ошибок» of Help on the shipped page + the shipped help module (mini DOM). The whole database file
// errdb-full.txt is fetched ONLY when the route help/errdb is opened, ONLY from the router (no other address: offline), once; the
// search finds a database code, a numeric code (full, area-number, number), an area, a former code (exact and family) and words in
// RU / EN / UK; a superseded record says «недействителен, заменён на X» with the offline link of X; every record has the anchor
// id="err-<CODE>" and the online link of the public database; #err-<CODE> opens the entry from any page; a failed read is shown with a
// retry button and never retried in a loop.
'use strict';
const fs=require('fs'),path=require('path'),assert=require('assert');
const {strip,ROOT}=require('./approved_page');
const {page,moduleSource,flush}=require('./help_page_harness');
const FULL=path.join(ROOT,'router/files/www/luci-static/resources/homensai-vpn/errdb-full.txt');
const TABLE=path.join(ROOT,'router/files/www/luci-static/resources/homensai-vpn/errdb.txt');
const fullText=fs.readFileSync(FULL,'utf8');
const records=fullText.split('\n').filter(l=>l.startsWith('VPN-')).map(l=>l.split('\t'));

function serve(p){
  const urls=[];
  p.c.fetch=(url)=>{urls.push(String(url));
    const u=String(url);
    if(u==='/luci-static/resources/homensai-vpn/errdb-full.txt')return Promise.resolve({ok:true,status:200,text:()=>Promise.resolve(fullText)});
    if(u==='/luci-static/resources/homensai-vpn/errdb.txt')return Promise.resolve({ok:true,status:200,text:()=>Promise.resolve(fs.readFileSync(TABLE,'utf8'))});
    return Promise.reject(new Error('not served: '+u));};
  return urls;
}
async function route(p,r){p.HV.help.r=r;p.T.render();await flush();await flush();return p.text('[data-help-host]');}
async function find(p,q){
  const input=p.q('#edb-q');assert(input,'the search field of «База ошибок»');input.value=q;
  const e=p.q('form[data-edb-search]').dispatch('submit');await flush();await flush();
  assert(e.defaultPrevented,'the form never reloads the page');
  return p.text('[data-help-host]');
}

(async()=>{
// ---------- the module carries the search; nothing of the database file is in the page or the module ----------
assert(moduleSource.includes('function edbPageHTML(')&&moduleSource.includes("homensai-vpn/errdb-full.txt"),'the help module carries the search');
// the UK / DE texts exist only in the file (the RU / EN titles of the page catalogue are still in the module: list for -112)
assert(!moduleSource.includes(records[0][14])&&!moduleSource.includes(records[0][15]),'the module does not carry the UK/DE texts: they stay in the file');

// ---------- lazy: opening Help reads nothing; the route help/errdb reads the file once ----------
const ru=await page({});const urls=serve(ru);
await ru.click('[data-act="helpall"]');await flush();
assert(!urls.some(u=>/errdb-full/.test(u)),'Help alone never reads the database file');
assert(ru.q('[data-r="errdb"]'),'the Help tree has «База ошибок»');
await ru.click('[data-r="errdb"]');await flush();await flush();
let t=ru.text('[data-help-host]');
assert(/База ошибок/.test(t)&&new RegExp('Записей: '+records.length).test(t),t.slice(0,600));
assert.strictEqual(urls.filter(u=>/errdb-full/.test(u)).length,1,'one read');
assert(urls.every(u=>u.indexOf('/luci-static/resources/homensai-vpn/')===0),'only the router files, no internet address: '+urls.join(' '));

// ---------- search by codes ----------
t=await find(ru,'VPN-OWN-150');
let rec=records.find(r=>r[0]==='VPN-OWN-150');
assert(ru.q('#err-VPN-OWN-150'),'the anchor of the entry');assert(t.includes(rec[8].slice(0,30)),'RU title');
assert(ru.q('#err-VPN-OWN-150').innerHTML.includes('href="https://homensai.github.io/ERROR-DATABASE/errors/VPN-OWN-150"'),'online link');
assert(ru.q('#err-VPN-OWN-150').innerHTML.includes('href="#err-VPN-OWN-150"'),'offline link');
t=await find(ru,'005-015-150');assert(ru.q('#err-VPN-OWN-150'),'numeric code');
t=await find(ru,'015-150');assert(ru.q('#err-VPN-OWN-150'),'area-number');
t=await find(ru,'vpn-own-150');assert(ru.q('#err-VPN-OWN-150'),'lower case');
t=await find(ru,'150');assert(/Найдено: \d+/.test(t)&&ru.q('a[href="#err-VPN-OWN-150"]')&&ru.q('a[href="#err-VPN-PAIR-150"]'),'a number gives every area');
t=await find(ru,'WAN-001');assert(ru.q('#err-VPN-MON-051'),'a former code: '+t.slice(0,300));
t=await find(ru,'PAIR-SOMETHING-NEW');assert(ru.q('#err-'+records.find(r=>r[4].split(',').includes('PAIR-*'))[0])&&/семейство/.test(t),'a family member');
t=await find(ru,'VPN-OWN');assert(/Найдено: 4\d\d/.test(t),'an area: '+t.slice(0,200));
t=await find(ru,'VPN-MTU');assert(ru.q('#err-'+records.find(r=>r[4].split(',').includes('VPN-MTU'))[0]),'VPN-MTU is a former code, not an area');
t=await find(ru,'NO-SUCH-CODE-XYZ');assert(/Ничего не найдено/.test(t));

// ---------- keywords RU / EN / UK ----------
t=await find(ru,'нет интернета');assert(ru.q('a[href="#err-VPN-MON-051"]')||ru.q('#err-VPN-MON-051'),'RU words: '+t.slice(0,300));
t=await find(ru,'no internet');assert(ru.q('a[href="#err-VPN-MON-051"]')||ru.q('#err-VPN-MON-051'),'EN words');
rec=records.find(r=>r[0]==='VPN-MON-051');
const ukWord=rec[10].split(/\s+/).filter(w=>w.length>=6)[0];
t=await find(ru,ukWord);assert(ru.q('a[href="#err-VPN-MON-051"]')||ru.q('#err-VPN-MON-051'),'UK word '+ukWord);
t=await find(ru,'серверы');assert(/Найдено: \d+/.test(t),'word forms');

// ---------- superseded and retired ----------
const sup=records.find(r=>r[2]==='superseded');
t=await find(ru,sup[0]);
assert(/Код недействителен, заменён на/.test(t)&&ru.q('#err-'+sup[0]).innerHTML.includes('href="#err-'+sup[5]+'"'),'superseded: the replacement link');
assert(ru.q('#err-'+sup[0]).innerHTML.includes('<s>'+sup[0]+'</s>'),'struck out');
const ret=records.find(r=>r[2]==='retired');
t=await find(ru,ret[0]);assert(/Не выдаётся, оставлен для старых журналов/.test(t),'retired');
assert.strictEqual(urls.filter(u=>/errdb-full/.test(u)).length,1,'still one read after all searches');

// ---------- English page ----------
const en=await page({lang:'en'});en.T.setLocale('en');serve(en);
await en.click('[data-act="helpall"]');await flush();
await route(en,'errdb/WAN-001');await flush();
t=en.text('[data-help-host]');
assert(en.q('#err-VPN-MON-051')&&/What to do/.test(t)&&/Public page of the database/.test(t),t.slice(0,400));

// ---------- #err-CODE from any page; a failed read: retry button, no loop ----------
const h=await page({hash:'#err-VPN-OWN-150'});await flush();
assert.strictEqual(h.HV.help&&h.HV.help.r,'errdb/VPN-OWN-150','#err-<CODE> opens the entry');
await flush();
assert(h.q('[data-act="hpedbretry"]'),'no fetch here: the failure is shown with a retry button');
const hu=serve(h);await flush();await flush();
assert.strictEqual(hu.length,0,'a failure is never retried by itself');
await h.click('[data-act="hpedbretry"]');await flush();await flush();
assert(h.q('#err-VPN-OWN-150'),'after the retry the entry is shown');

// ---------- the code card of the page links its database entry offline ----------
assert(moduleSource.includes('data-errdb-offline'),'the code card line has the offline link');
console.log('ERRDB-SEARCH-UI-OK records='+records.length);
})().catch(e=>{console.error(e);process.exit(1);});
