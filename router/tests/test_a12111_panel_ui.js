// a12-111 rc2 (owner 01.12 ~18:00, after the screenshots of «Режимы и настройки»: «нормально» + a menu item): the page «Панель состояния» /
// «Status panel» on the SHIPPED page (ui/indicators.js pagePanel), synthetic own-VPN fixtures of the preview:
//   - the menu item right after «Главная» (6 items), with the live lamp of the worst indicator; route #panel; «Главная» keeps its card
//   - the page: the summary (the state + the counts of problems / attention / on / off / no data), the lamps of the channels (the pair:
//     carrier + reserve, each lane with its server and protocol), the card «Режимы и настройки», the last problem codes (code + numeric
//     code + decoding + #err-<code> link into the error database), the last internet loss (status.netloss.last: «нет данных» until wired)
//   - RU / EN (no Cyrillic in EN), no write, the CSS of narrow screens
'use strict';
const fs=require('fs'),path=require('path'),vm=require('vm'),assert=require('assert');
const {load,ROOT}=require('./approved_page');
const strip=h=>String(h).replace(/<\/?(?:span|a|b)\b[^>]*>/g,'').replace(/<[^>]*>/g,' ').replace(/&nbsp;|&#39;|&quot;|&amp;/g,' ').replace(/\s+/g,' ').trim();
function fixture(sc){
  const c={location:{search:'?sc='+sc},localStorage:{getItem:()=>null,setItem(){}},document:{querySelectorAll:()=>[]},setTimeout(){},Date,Math,Object,Array,URLSearchParams,JSON};
  c.window=c;vm.createContext(c);vm.runInContext(fs.readFileSync(path.join(ROOT,'qa/ui-preview/fixture-own.js'),'utf8'),c);
  return JSON.parse(JSON.stringify(c.fixtureOwn()));
}
const F=fixture('own'),F8=fixture('lanes8');
function page(lang,base,ms){const P=load({lang});const s=JSON.parse(JSON.stringify(base||F));if(ms)ms(s);P.T.ovTake(s);P.T.HV.page='panel';P.T.snap();return P;}

(async()=>{
  const shell=fs.readFileSync(path.join(ROOT,'router/ui/shell.js'),'utf8'),views=fs.readFileSync(path.join(ROOT,'router/ui/views.js'),'utf8');
  assert(/var MENU=\[\['home','Главная','Home'\],\['panel','Панель состояния','Status panel'\],(?:\['stats','Статистика','Statistics'\],)?\['servers'/.test(shell),'the menu item right after «Главная»');
  assert(shell.includes('panel:pagePanel')&&views.includes("['home','panel','stats','servers','settings','log','help','exp']")&&views.includes("['servers','log','panel','stats']"),'the page and its route #panel');
  for(const lang of ['ru','en']){
    const ru=lang==='ru',W=(a,b)=>ru?a:b;
    // ---------- the menu ----------
    const P=page(lang,F8);
    const hdr=P.T.shellHeader();
    const items=(hdr.match(/data-act="(?:page|helpall)" data-p="(\w+)"/g)||[]).map(x=>x.replace(/.*data-p="(\w+)"/,'$1'));
    assert.deepStrictEqual(items,['home','panel','stats','servers','settings','log','help'],lang+' the menu of 7 (a12-112: + «Статистика»), the panel second');
    assert(new RegExp('data-p="panel" aria-current="page" class="pmenu"><span data-b="sh.pmenu"></span>'+W('Панель состояния','Status panel')+'<').test(hdr),lang+' the item is current on its page, with the lamp slot');
    const ml=P.T.B['sh.pmenu']();assert(/data-ind-menu="(r|y|g|n)"/.test(ml),lang+' the menu lamp');
    assert(/data-ind-menu="g"/.test(ml),lang+' the internet works: the menu lamp is the band lamp, green (a13-159); the blocked lane is red on its own row');
    // ---------- the page ----------
    const pg=P.T.pages.panel();
    for(const b of ['sh.nodata','sh.psum','sh.pch','sh.pcodes','sh.ploss','sh.ind'])assert(pg.includes('data-b="'+b+'"'),lang+' panel binding '+b);
    assert(pg.indexOf('sh.psum')<pg.indexOf('sh.pch')&&pg.indexOf('sh.pch')<pg.indexOf('sh.ind'),lang+' order: summary, channels, indicators');
    assert(pg.includes(W('Панель состояния','Status panel'))&&/data-act="hq" data-h="own-indicators"/.test(pg),lang+' title and Help');
    // the summary: the state band and the five counts (the same numbers as the card)
    const sum=P.T.B['sh.psum'](),ind=P.T.B['sh.ind']();
    for(const k of ['bad','warn','on','off','nd'])assert(new RegExp('data-psum="'+k+'"><div class="big">\\d+<').test(sum),lang+' count '+k);
    const cnt=k=>(ind.match(new RegExp('data-ind-st="'+k+'"','g'))||[]).length;
    for(const k of ['bad','warn','on','off','nd'])assert(sum.includes('data-psum="'+k+'"><div class="big">'+cnt(k)+'<'),lang+' '+k+' = the card count');
    assert(/data-psum-state="/.test(sum)&&/data-lamp-state="[gyrn]"/.test(sum),lang+' the state lamp');
    // the channels: the pair (carrier + reserve) and one lamp per lane (8) with the server and protocol
    const ch=P.T.B['sh.pch']();
    assert(/data-pch="pair-primary"/.test(ch)&&/data-pch="pair-reserve"/.test(ch),lang+' the pair: carrier and reserve');
    assert.strictEqual((ch.match(/data-pch="lane-/g)||[]).length,8,lang+' one lamp per lane');
    const lane=id=>ch.match(new RegExp('<li class="pch" data-pch="lane-'+id+'">([\\s\\S]*?)</li>'))[1];
    assert(/data-lamp-state="g"/.test(lane('c4'))&&strip(lane('c4')).includes('WireGuard'),lang+' a working lane: green, WireGuard');
    assert(/data-lamp-state="r"/.test(lane('c6'))&&/VPN-OWN-073 \(005-015-073\) — /.test(strip(lane('c6'))),lang+' the blocked lane: red with its code');
    assert(/data-lamp-state="n"/.test(lane('c8')),lang+' the lane switched off: grey');
    // the last problem codes: code + numeric code + decoding + the error database link
    const cd=P.T.B['sh.pcodes']();
    assert(/data-pcode="VPN-OWN-073"/.test(cd)&&/VPN-OWN-073 \(005-015-073\) — /.test(strip(cd)),lang+' a problem code with its decoding');
    assert(/href="#err-VPN-OWN-073" class="small" data-pcode-db>/.test(cd),lang+' the link into the error database');
    // the last internet loss: no data until status.netloss is wired; then the time, the duration, the cause
    assert(/data-ploss="nd"/.test(P.T.B['sh.ploss']()),lang+' no netloss yet = no data');
    const Q=page(lang,F,s=>{s.netloss={day:2,week:5,last:{w0:1764600000,ds:413,cause:'server',code:'VPN-OWN-054'}};});
    const lo=strip(Q.T.B['sh.ploss']());
    assert(/data-ploss="last"/.test(Q.T.B['sh.ploss']())&&lo.includes(W('41 с','41 s'))&&lo.includes(W('VPN-сервер перестал отвечать','the VPN server stopped answering'))&&/VPN-OWN-054 \(005-015-054\) — /.test(lo)&&lo.includes(W('за 24 часа: 2','in 24 hours: 2')),lang+' the last loss: '+lo);
    assert(/data-ploss="none"/.test(page(lang,F,s=>{s.netloss={day:0,week:0};}).T.B['sh.ploss']()),lang+' recorded, none yet');
    // no module answer: no invented channel
    const N=load({lang,ownUnread:true});N.T.HV.page='panel';N.T.snap();
    assert(!/data-pch="lane-/.test(N.T.B['sh.pch']()),lang+' no answer: no lanes invented');
    // EN: no Cyrillic in the rendered panel parts (fixture names of lanes are Russian - they are data, the labels are checked)
    if(!ru){const txt=strip(sum+P.T.B['sh.pcodes']()+N.T.B['sh.pch']()+P.T.B['sh.ploss']()).replace(/«[^»]*»/g,'');assert(!/[А-Яа-яЁё]/.test(txt),'en: no Cyrillic: '+txt.match(/.{0,30}[А-Яа-яЁё].{0,30}/));}
    // the menu click opens the page; nothing is written
    const C=page(lang,F);C.T.HV.page='home';const before=C.methods().length;C.T.HV.root={contains:()=>true,querySelectorAll:()=>[],querySelector:()=>null};
    try{C.T.onClick({target:{closest:()=>({dataset:{act:'page',p:'panel'},tagName:'BUTTON',getAttribute(){return null;},setAttribute(){}})},preventDefault(){},stopPropagation(){}});}catch(e){}
    C.T.HV.root=null;assert.strictEqual(C.T.HV.page,'panel',lang+' the menu opens the panel');
    await C.flush();assert.deepStrictEqual(C.methods().slice(before).filter(m=>!/^(ownvpn_status|ownvpn_view|ownvpn_state)$/.test(m)),[],lang+' no write');
    // «Главная» keeps its card
    assert(C.T.pages.home().includes('data-b="sh.ind"'),lang+' the home page keeps the card');
  }
  const css=fs.readFileSync(path.join(ROOT,'router/ui/indicators.css'),'utf8');
  assert(/@media \(max-width:899px\)\{\.hvx \.ptwo\{grid-template-columns:1fr\}\}/.test(css),'one column of cards below 900 px');
  assert(/@media \(max-width:599px\)\{\.hvx \.psum-g\{grid-template-columns:repeat\(3,minmax\(0,1fr\)\)/.test(css),'three counts per row on a phone');
  assert(/\.hvx \.pch-t,\.hvx \.pch-v\{[^}]*min-width:0;overflow-wrap:anywhere/.test(css),'long server names wrap');
  console.log('test_a12111_panel_ui OK');
})().catch(e=>{console.error(e);process.exit(1);});
