// a12-18 (owner 12.11.2026): «Загрузка по секундам / Boot by seconds» in the console Log tab. Read-only RPC boot_timeline
// (boot_timeline_rpc.py / lua/boot_timeline_rpc.lua): the lines come formatted in both languages; the page shows the ones of
// its language in a monospace block, asks the router at most once a minute, escapes everything, has a help topic.
'use strict';
const fs=require('fs'),path=require('path'),assert=require('assert');
const {load,ROOT}=require('./approved_page');
const cases=JSON.parse(fs.readFileSync(path.join(ROOT,'router/tests/boot_timeline_rpc_cases.json'),'utf8'));
const reply=cases.worlds.find(w=>w.name.startsWith('first open during the boot')).expect.reply;
const help=fs.readFileSync(path.join(ROOT,'router/help_panel.inc.js'),'utf8');

(async()=>{
  for(const lang of ['ru','en']){
    let asked=0;
    const p=load({lang,answers:{boot_timeline:()=>{asked++;return reply;}}});
    let h=p.T.tabs.log();
    assert(h.includes(lang==='ru'?'Загрузка по секундам':'Boot by seconds'),lang+' block title in the Log tab');
    assert(h.includes('data-h="boot-timeline"'),lang+' help button of the block');
    assert(h.includes('<div data-lazy="boot"></div>'),lang+' closed: nothing is asked');
    assert.strictEqual(asked,0,lang+' no RPC while the block is closed');
    p.T.HV.open.dBoot=true;
    h=p.T.tabs.log();
    assert(h.includes(lang==='ru'?'Загрузка…':'Loading…'),lang+' placeholder while the router answers');
    await p.flush();
    assert.strictEqual(asked,1,lang+' one RPC');
    assert.strictEqual(JSON.stringify(p.calls.filter(c=>c.method==='boot_timeline').map(c=>[c.params,c.args])),'[[[],[]]]',lang+' boot_timeline without arguments');
    h=p.T.tabs.log();
    assert.strictEqual(asked,1,lang+' within a minute: no second RPC');
    const want=reply.lines[lang].map(l=>l.replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;').replace(/'/g,'&#39;')).join('\n');
    assert(h.includes('<pre class="hv-cmd">'+want+'</pre>'),lang+' the lines of the page language, monospace');
    assert(h.includes(lang==='ru'?'+070 с  Auto   клиенты в интернете через WireGuard · Германия · 185.230.12.34 (10004_2006)':'+070 s  Auto   clients online via WireGuard · Germany · 185.230.12.34 (10004_2006)'),lang+' server by the standard line');
  }
  { // hostile text is escaped; an empty log and a failed RPC say so
    const p=load({lang:'en',answers:{boot_timeline:()=>({lines:{en:['+001 s  GL     <img src=x onerror=alert(1)>'],ru:[]}})}});
    p.T.HV.open.dBoot=true;p.T.tabs.log();await p.flush();
    const h=p.T.tabs.log();assert(!h.includes('<img')&&h.includes('&lt;img'),'escaped');
    const e=load({lang:'ru',answers:{boot_timeline:()=>({lines:{ru:[],en:[]}})}});e.T.HV.open.dBoot=true;e.T.tabs.log();await e.flush();
    assert(e.T.tabs.log().includes('Журнал загрузки пуст.'),'empty log');
    let tries=0;
    const f=load({lang:'en',answers:{boot_timeline:()=>{tries++;return Promise.reject(new Error('down'));}}});f.T.HV.open.dBoot=true;
    f.T.tabs.log();await f.flush();
    assert(f.T.tabs.log().includes('Loading…')&&tries===2,'a failed RPC is asked again at the next render (no stale cache)');
    await f.flush();
  }
  { // help topic RU/EN
    const line=help.split('\n').find(l=>l.includes('"id": "boot-timeline"'));
    assert(line,'help topic boot-timeline');
    const topic=JSON.parse(line.trim().replace(/,$/,''));
    assert(topic.title[0].startsWith('Boot by seconds')&&topic.title[1].startsWith('Загрузка по секундам'),'RU/EN title');
    assert(topic.steps.every(s=>s.t.length===2&&s.t[0]&&s.t[1]),'every step in both languages');
  }
  console.log('PASS: Log tab «Boot by seconds»: closed = no RPC, one RPC per minute, lines of the page language in a monospace block, servers by the standard line, escaped, help topic RU/EN');
})().catch(e=>{console.error(e);process.exitCode=1;});
