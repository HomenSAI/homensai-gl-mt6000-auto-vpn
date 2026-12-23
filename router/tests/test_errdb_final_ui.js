// HomenS.AI Auto VPN · © 2026 Serhii Khomenko · https://homensai.com/
// a12-111 errdb-final (owner 01.12.2026 «-111 — финальная сборка, включить всё по максимуму»), on the SHIPPED page + help module:
//  item 3: the main page does not read errdb.txt at boot; the first former product code shown reads it ONCE (on demand); an own /
//          database code never reads it; offline (the read fails) every code is still a link with its title, and the read is not repeated;
//  item 2: a code in a Help text - the Telegram message examples of «own-telegram-mode» / «telegram-layout» - links its database entry
//          (#err-<CODE>, offline);
//  item 5: the general Help search shows the records of the error database (a database code first, words after the Help results);
//  item 4: a database file that cannot be read is said with its code VPN-OWN-677 (005-015-677) + decoding, a retry button, no loop.
'use strict';
const fs=require('fs'),path=require('path'),assert=require('assert');
const {load,strip,pageSource,ROOT}=require('./approved_page');
const {page,moduleSource,flush}=require('./help_page_harness');
const FULL=path.join(ROOT,'router/files/www/luci-static/resources/homensai-vpn/errdb-full.txt');
const TABLE=path.join(ROOT,'router/files/www/luci-static/resources/homensai-vpn/errdb.txt');
const T_URL='/luci-static/resources/homensai-vpn/errdb.txt',F_URL='/luci-static/resources/homensai-vpn/errdb-full.txt';
const settle=async()=>{for(let i=0;i<4;i++)await flush();};

function serve(c,fail){
  const urls=[];
  c.fetch=url=>{const u=String(url);urls.push(u);
    if(fail)return Promise.reject(new Error('offline'));
    if(u===F_URL)return Promise.resolve({ok:true,status:200,text:()=>Promise.resolve(fs.readFileSync(FULL,'utf8'))});
    if(u===T_URL)return Promise.resolve({ok:true,status:200,text:()=>Promise.resolve(fs.readFileSync(TABLE,'utf8'))});
    return Promise.reject(new Error('not served: '+u));};
  return urls;
}
async function route(p,r){p.HV.help.r=r;p.T.render();await settle();return p.text('[data-help-host]');}

(async()=>{
// ---------- item 3: no read at boot, one read at the first former code ----------
const src=pageSource(),boot=src.slice(src.indexOf('function boot(root,data){'));
const bootBody=boot.slice(0,boot.indexOf('\nfunction '));
assert(bootBody.length>200&&!/errorDbLoad\(/.test(bootBody),'views.boot no longer reads errdb.txt');
assert(/ERRDB_DONE\.push\(/.test(bootBody),'views.boot repaints the codes when the table arrives');

const P=load({lang:'ru'});const urls=serve(P.c);
assert.strictEqual(urls.length,0,'nothing read by loading the page');
let own=P.T.codeText('VPN-OWN-001');
assert(/^VPN-OWN-001 \(005-015-001\) — /.test(own),'an own code carries its numeric code without the table: '+own);
P.T.codeText('VPN-INST-187');
assert.strictEqual(urls.length,0,'own / database codes never read the table');
let line=P.T.codeText('WAN-001');
assert(/^WAN-001 — \S/.test(line),'before the table arrives: the code with its title: '+line);
assert.deepStrictEqual(urls,[T_URL],'the first former code reads errdb.txt once, from the router');
await settle();
line=P.T.codeText('WAN-001');
assert.strictEqual(line.indexOf('VPN-MON-051 (005-002-051) WAN-001 — '),0,'after the read: database code + numeric code: '+line);
P.T.codeFull('SWITCH-002');P.T.codeNum('COMMITTED');
assert.strictEqual(urls.length,1,'read once');

// offline: the read fails - every code is still a link with its title, no second read
const O=load({lang:'en'});const ou=serve(O.c,true);
const full1=O.T.codeFull('WAN-001');await settle();
const full2=O.T.codeFull('WAN-001');
for(const h of [full1,full2]){
  assert(h.includes('data-act="code" data-code="WAN-001"'),'offline: the code stays clickable: '+h);
  assert(/— <span class="cdec">\S/.test(h),'offline: the code keeps its title: '+h);}
O.T.codeText('SWITCH-002');O.T.codeNum('COMMITTED');await settle();
assert.strictEqual(ou.length,1,'a failed read is not repeated: '+ou.join(' '));

// ---------- item 2: codes in the Telegram examples of Help link their database entry ----------
const ru=await page({});const ru_urls=serve(ru.c);
await ru.click('[data-act="helpall"]');await flush();
let t=await route(ru,'t/own-telegram-mode');
const a=ru.q('a[href="#err-VPN-OWN-095"]');
assert(a,'the Telegram example «VPN-OWN-095 (005-015-095) OWN-ACCOUNT-SUSPECT — …» links its entry: '+t.slice(0,300));
assert(a.innerHTML==='VPN-OWN-095'&&a.getAttribute('data-errdb-offline')!==null,'an offline link of the database entry');
assert(/VPN-OWN-095 \(005-015-095\) OWN-ACCOUNT-SUSPECT/.test(t),'the example text is kept word for word');
await route(ru,'t/telegram-layout');
assert(ru.q('a[href="#err-VPN-OWN-380"]')&&ru.q('a[href="#err-VPN-OWN-491"]'),'telegram-layout: the codes of the timeline notices link their entries');
assert(!ru_urls.some(u=>u===F_URL),'a topic page reads no database file');
assert(/function hpRich\(text\)\{[^\n]*#err-/.test(moduleSource),'hpRich links the database codes');

// ---------- item 5: the general search shows the database records ----------
t=await route(ru,'search/VPN-OWN-150');
assert(/В базе ошибок/.test(t)&&ru.q('a[href="#err-VPN-OWN-150"]'),'a database code: its record in the general search: '+t.slice(0,400));
const host=ru.q('[data-help-host]').innerHTML;
assert(host.indexOf('edb-in-search')<host.indexOf('hp-results')||host.indexOf('hp-results')<0,'a database code: the records first');
assert.strictEqual(ru_urls.filter(u=>u===F_URL).length,1,'the database file is read once, at the first search');
t=await route(ru,'search/005-002-051');
assert(ru.q('a[href="#err-VPN-MON-051"]'),'a numeric code');
t=await route(ru,'search/нет интернета');
assert(/Найдено: [1-9]/.test(t)&&ru.q('ol.hp-results'),'the Help results stay');
assert(ru.qa('.edb-list a').filter(x=>/^#err-VPN-/.test(x.getAttribute('href'))).length===8,'words: the first 8 database records after the Help results: '+t.slice(-400));
assert(ru.q('[data-r="errdb/'+encodeURIComponent('нет интернета')+'"]'),'and a link to all of them in «База ошибок»');
const h2=ru.q('[data-help-host]').innerHTML;
assert(h2.indexOf('hp-results')<h2.indexOf('edb-in-search'),'words: Help first, then the database');
assert(/Записей: \d+/.test(t),'the number of records and the link to all of them');
assert.strictEqual(ru_urls.filter(u=>u===F_URL).length,1,'still one read');

// ---------- item 4: the file cannot be read: the code VPN-OWN-677, a retry button, no loop ----------
const off=await page({lang:'en'});off.T.setLocale('en');const offu=serve(off.c,true);
await off.click('[data-act="helpall"]');await flush();
t=await route(off,'search/VPN-OWN-150');
assert(/VPN-OWN-677 \( ?005-015-677 ?\) — The error database did not load from the router \(offline\)/.test(t),'the code + numeric code + decoding: '+t.slice(t.indexOf('Results'),t.indexOf('Results')+900));
assert(off.q('[data-act="code"][data-code="VPN-OWN-677"]')&&off.q('[data-act="hpedbretry"]'),'the code opens its card (offline); a retry button');
const n=offu.length;await route(off,'search/VPN-OWN-150');await settle();
assert.strictEqual(offu.length,n,'never retried by the repaint');
assert(/In the error database/.test(t)&&/Found: /.test(t),'the Help results are still shown');
t=await route(off,'errdb/VPN-OWN-150');
assert(/VPN-OWN-677 \( ?005-015-677 ?\) — The error database did not load/.test(t)&&off.q('[data-act="hpedbretry"]'),'«База ошибок» says the same code');
await off.click('[data-act="hpedbretry"]');await settle();
assert(offu.length>n,'the button reads again');
// Nano efB2 D4: «Try again» in the search section repaints the search page once the file is read
t=await route(off,'search/VPN-OWN-150');assert(off.q('[data-act="hpedbretry"]'),'still offline: the button');
serve(off.c,false);await off.click('[data-act="hpedbretry"]');await settle();
assert(off.q('a[href="#err-VPN-OWN-150"]')&&!off.q('[data-act="hpedbretry"]'),'after the retry the search shows the record: '+off.text('[data-help-host]').slice(0,300));
// Nano efB2 D5: no Help result but database records: the page does not say a bare «nothing found»
const nh=await page({});serve(nh.c);await nh.click('[data-act="helpall"]');await flush();
t=await route(nh,'search/005-015-677');
if(!nh.q('ol.hp-results'))assert(/записи базы ошибок — в разделе «В базе ошибок»/.test(t)&&nh.q('a[href="#err-VPN-OWN-677"]'),'no Help result: the database records are pointed to: '+t.slice(0,500));
else assert(nh.q('a[href="#err-VPN-OWN-677"]'));
console.log('ERRDB-FINAL-UI-OK');
})().catch(e=>{console.error(e);process.exit(1);});
