// a12-83 (owner 26.11.2026 decision 30, «Используй его и внедри его в наш код»): «Настройки» organised like the approved mockup
// (private/ownvpn/ui-servers-mockup): Настройки › Свой VPN › «Режим и мост» | «Серверы и линии» | «Линии и правила» | «Остановки» | «Журнал»,
// then «Система», «Уведомления в Telegram». The menu item «Серверы и линии» opens Настройки › Свой VPN › Серверы и линии - the mockup page
// itself (ovservers<N>.js mounted inside the page, ONE implementation), with its organisation kept: the server states and colours, the switch
// per server and per line card, the order controls, the filters, «Держать страну» on the line card, the sticky save bar.
// «Остановки»: every rule of ov_stops with its explanation, default, current value, on/off (RPC ownvpn stop:<id>) and code. No browser.
'use strict';
const fs=require('fs'),vm=require('vm'),path=require('path'),assert=require('assert');
const {load,strip,ROOT,app}=require('./approved_page');
const number=app.ui_module.replace('dashboard','');
const src=fs.readFileSync(path.join(ROOT,'router/files/www/luci-static/resources/homensai-vpn/ovservers'+number+'.js'),'utf8');
const STOPS=fs.readFileSync(path.join(ROOT,'router/ui/stops_data.js'),'utf8');
const FIX=fs.readFileSync(path.join(ROOT,'qa/ui-preview/fixture-own.js'),'utf8');
const esc=s=>String(s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const flush=()=>new Promise(r=>setTimeout(r,30));
const plain=x=>JSON.parse(JSON.stringify(x));

async function own(lang,answers){
  let fo=null;const box={location:{search:'?sc=own'},URLSearchParams,Date,Math,document:{createElement:()=>({append(){},setAttribute(){}}),createTextNode:()=>({})},window:{}};
  box.window=box;vm.createContext(box);vm.runInContext(FIX,box);fo=box.fixtureOwn;
  const p=load({lang:lang||'ru',query:'&sc=own',answers:Object.assign({ownvpn_status:()=>fo()},answers||{})});
  p.T.OVS.t=0;p.T.B.ovcard();await flush();p.T.snap();return p;
}

(async()=>{
// ---------- the settings sub-pages (own VPN and GL + Auto) ----------
for(const lang of ['ru','en']){
  const ru=lang==='ru';
  const p=await own(lang);
  assert.equal(p.T.infoSnap().src,'own');
  assert.deepEqual(p.T.ssetList().map(x=>x[0]),['mode','servers','rules','stops','journal','system','stick','tg'],lang+' own: the sub-pages of the mockup + the product parts');
  for(const k of p.T.ssetList().map(x=>x[0])){
    p.T.HV.sset=k;const h=p.T.pages.settingsOne();
    assert(h.includes('data-sset="'+k+'"')&&h.includes('data-act="sset" data-v="'+k+'" aria-selected="true" aria-current="page"'),lang+' '+k+': the sub-page and its tab');
    const crumb=strip((h.match(/<p class="crumb shcrumb"[^>]*>[\s\S]*?<\/p>/)||[''])[0]).replace(/\s+/g,' ').trim();
    const grp=['system','stick','tg'].includes(k)?'':(ru?'Свой VPN › ':'Own VPN › ');
    assert(crumb.startsWith((ru?'Настройки › ':'Settings › ')+grp),lang+' '+k+': the crumb «'+crumb+'»');
    if(!ru)assert(!/[А-Яа-яЁё]/.test(strip(h).replace(/«[^»]*»/g,'').replace(/Русский/g,'')),lang+' '+k+': no Russian in EN (the language name «Русский» is native)');
  }
  // the menu item «Серверы и линии» opens the page inside the settings; the item, not «Настройки», is current there
  p.T.HV.page='servers';p.T.HV.sset=null;p.T.render&&0;
  const html=p.T.pages.servers();assert(html.includes('data-svhost="srv"')&&p.T.HV.page==='settings'&&p.T.HV.sset==='servers',lang+' menu → Настройки › Свой VPN › Серверы и линии');
  const menu=p.T.menuHTML();assert(/data-p="servers" aria-current="page"/.test(menu)&&!/data-p="settings" aria-current="page"/.test(menu),lang+' the menu marks «Серверы и линии»');
  p.T.HV.sset='rules';assert(p.T.pages.settingsOne().includes('data-svhost="rules"'),lang+' «Линии и правила» = the same module, its second view');
  p.T.HV.sset='mode';const m=p.T.pages.settingsOne();
  for(const id of ['mode','hold_gl','server_first','fails_needed','flap_replace','walk_fresh','bridge','bridge_back','return_primary','bridge_budget','bridge_stable','net_lan','lines'])
    assert(m.includes('data-row="'+id+'"'),lang+' «Режим и мост»: '+id);
  assert(m.includes('data-open="fold-gl"')&&m.includes('data-act="ownvpn"')&&m.includes('data-sv-state'),lang+' «Режим и мост»: the module state, the full window, «Что забрал у GL» folded');
  p.T.HV.sset='system';const s=p.T.pages.settingsOne();
  for(const id of ['lang','theme','view','version'])assert(s.includes('data-row="'+id+'"'),lang+' «Система»: '+id);
  assert(/data-open="fold-expert"[\s\S]*data-open="fold-auto"[\s\S]*data-open="fold-exp"/.test(s),lang+' «Система»: expert, Auto (not used now) and experimental folded');
  p.T.HV.sset='tg';assert(p.T.pages.settingsOne().includes('id="sec-tg"'),lang+' «Уведомления в Telegram»');
  p.T.HV.sset='journal';assert(p.T.pages.settingsOne().includes('data-b="sh.events.d"'),lang+' «Журнал»: the module journal');
}
{ // GL + Auto: Auto's own settings take the place of the own-VPN parts, «Серверы ведёт GL»
  const p=load({lang:'ru'});p.T.snap();
  assert.equal(p.T.infoSnap().src,'gl');
  assert.deepEqual(p.T.ssetList().map(x=>x[0]),['auto','mode','servers','rules','stops','journal','system','stick','tg'],'GL: the sub-pages (a95 F94-02: + «Режим и мост», «Остановки»)');
  p.T.HV.sset=null;const a=p.T.pages.settingsOne();
  assert(a.includes('data-sset="auto"')&&a.includes('id="sec-pair"')&&a.includes('id="sec-rules"')&&a.includes('id="sec-load"')&&a.includes('data-row="mode"'),'GL: «Режим и Auto» = the mode + pair, rules, load');
  p.T.HV.sset='servers';const v=p.T.pages.settingsOne();assert(v.includes('Серверы ведёт GL')&&v.includes('data-svhost="srv"'),'GL: «Серверы ведёт GL» + the module copy');
  p.T.HV.sset='stops';assert(p.T.pages.settingsOne().includes('data-sset="stops"'),'GL: a95 F94-02 - the stops page stays editable (applies at the next start)');
}
console.log('PASS: settings = the sub-pages of the mockup (own VPN / GL + Auto), crumb, tabs, the menu item «Серверы и линии» opens the page inside the settings');

// ---------- «Остановки»: every rule of ov_stops ----------
{
  const box={};vm.createContext(box);vm.runInContext(STOPS,box);const R=box.OV_STOPS,G=box.OV_STOP_GROUPS;
  assert(R.length>=70&&G.length===7,'the generated table: '+R.length+' rules, 7 groups');
  for(const lang of ['ru','en']){
    const p=await own(lang,{ownvpn:()=>({done:true,code:'VPN-OWN-150'})});p.T.HV.sset='stops';const h=p.T.pages.settingsOne(),text=strip(h);
    for(const r of R){
      const row=(h.match(new RegExp('<tr data-row="stop_'+r[0]+'"[\\s\\S]*?</tr>'))||[''])[0];
      assert(row,lang+' rule '+r[0]+' shown');
      assert(strip(row).includes(strip(esc(lang==='ru'?r[6]:r[7])).slice(0,40)),lang+' '+r[0]+': its explanation');
      assert(row.includes('data-cfull="'+r[4]+'"')&&row.includes(r[5]),lang+' '+r[0]+': code + numeric code');
      if(r[9])assert(row.includes('data-stop-fixed="safety"')&&!row.includes('role="switch"'),lang+' '+r[0]+': a safety rule is never switched');
      else if(!r[8])assert(row.includes('data-stop-fixed="always"'),lang+' '+r[0]+': not switchable');
      else assert(row.includes('role="switch"')&&row.includes('data-setrow="stop_'+r[0]+'"')&&/ checked/.test(row),lang+' '+r[0]+': on/off, on by default');
    }
    for(const g of G)assert(text.includes(lang==='ru'?g[0]:g[1]),lang+' group '+g[0]);
    for(const id of ['ovpn_gap','ovpn_per10','ovpn_pause','ovpn_unclean'])assert(h.includes('data-row="'+id+'"')&&!h.includes('data-pending="'+id+'"')&&h.includes('id="st-'+id+'"'),lang+' OpenVPN logins: '+id+' is a live row (a12-82 merged)');
    assert(h.includes('data-row="stop_master"'),lang+' the master switch');
    // a switch saves through its RPC: ownvpn stop:<id> 0 (one rule) / stop:master 0
    const sw=R.find(r=>r[8]&&!r[9])[0];
    assert(p.T.setInput({dataset:{setrow:'stop_'+sw},checked:false,value:''}),'input taken');
    // a12-94 A-03: an account protection asks first (the risk named, VPN-OWN-326) and saves only after «Выключить, я понимаю риск»
    const risk=async id=>{const m0=p.modals.length,r=await p.T.setSave(id);if(r!==false||p.modals.length===m0)return r;const m=p.modals[p.modals.length-1];
      assert(/VPN-OWN-326/.test(m.body)&&m.buttons.some(b=>b.cls==='danger'),'the risk question names the code');m.buttons.find(b=>b.cls==='danger').fn();for(let i=0;i<5;i++)await flush();return true;};
    let n=p.calls.length;assert.equal(await risk('stop_'+sw),true,'saved');
    let c=p.calls.slice(n);assert.deepEqual([c[0].method,c[0].params,c[0].args],['ownvpn',['action','version'],['stop:'+sw,0]],'exactly its RPC');
    assert.equal(p.T.ovSt().settings.stops.rules[sw],false,'the page shows the saved state');
    assert(p.T.setInput({dataset:{setrow:'stop_master'},checked:false,value:''}));n=p.calls.length;const mm=p.modals.length;assert.equal(await p.T.setSave('stop_master'),false,'A-03: the master asks first');
    assert(p.modals.length===mm+1&&p.calls.length===n,'A-03: nothing sent before the answer');await risk('stop_master');
    c=p.calls.slice(n);assert.deepEqual([c[0].params,c[0].args],[['action','version','ack'],['stop:master',0,'risk']],'the master switch (a95 F94-06: + the risk ack)');
    assert.equal(p.T.ovSt().settings.stops.master,'off');
    // a safety rule has no input at all
    const safe=R.find(r=>r[9])[0];assert.equal(p.T.setInput({dataset:{setrow:'stop_'+safe},checked:false,value:''}),false,'no safety switch');
    // a value the page edits elsewhere links to it
    assert(/data-stop-live="fails_needed"/.test(h),lang+' fails_needed: the value is edited in «Режим и мост»');
  }
}
console.log('PASS: «Остановки» - every ov_stops rule with explanation, default, value, code; switchable ones save stop:<id>; safety never switchable; OpenVPN logins live');

// ---------- the servers page (the mockup's organisation kept) ----------
{
  const S=(id,st,ping,x)=>Object.assign({id,proto:'wg',name:'n-'+id,host:'198.51.100.'+id.slice(1),host_name:null,port:51820,transport:'udp',country:'de',account:'i1',psk:false,origin:'gl',enabled:true,usable:true,code:null,leaving:null,state:st,pause_left:st==='pause'?180:null,checked_ago:ping==null?null:60,ping_ms:ping,first_s:ping==null?null:ping/100,answers:3,refusals:1,carries:[],reserves:[],lines:[{line:'c1',tunnel:'t1',walk:true,why:null}],pin:false},x||{});
  const fixture={done:true,code:null,api:1,rev:7,mode:'on',limits:{servers_per_wg:32,servers_total:256,ops:200,name:64},
    order:{wg:{mode:'fastest',mode_own:false,pin:null,ids:['s1','s2','s3','s4','s5','s6']},ovpn:{mode:'list',mode_own:true,pin:null,ids:['h1']}},
    accounts:[{id:'i1',provider:'fixture',servers:6}],profiles:[{id:'v1',servers:1,login:true}],
    servers:[S('s1','off',5,{enabled:false}),S('s2','dead',10),S('s3','pause',11),S('s4','unknown',null),S('s5','alive',50),S('s6','carrier',60,{carries:['c1']}),S('h1','reserve',30,{proto:'ovpn',profiles:['v1'],reserves:['c1']})],
    lines:[{line:'c1',role:'pair',set:null,name:null,enabled:true,order:0,active:'t1',primary:'t1',end:'block',off:'pair',fallback:null,other_protocol:true,hold:{on:true,country:'de',leave:true,after:30,to:['pl'],state:'hold'},
      members:[{tunnel:'t1',proto:'wg',dev:'ovw1',server:'s6',countries:['de'],servers:['s1','s2','s3','s4','s5','s6'],other:[],walk:['s5','s4']},{tunnel:'v1',proto:'ovpn',dev:'ovo1',server:'h1',countries:null,servers:['h1'],other:[],walk:[]}]},
      {line:'c2',role:'lane',set:'youtube',name:'YouTube',enabled:true,order:1,active:'t2',primary:null,end:'block',off:'pair',fallback:{on:true,countries:['nl'],locked:false},other_protocol:false,hold:{on:false,country:null,leave:false,after:30,state:'off'},
      members:[{tunnel:'t2',proto:'wg',dev:'ovw2',server:'s5',countries:['de'],servers:['s5'],other:[],walk:[]}]}],
    removed:[],last_edit:null,unsupported:[]};
  for(const lang of ['ru','en']){
    const ru=lang==='ru',log=[];
    const ctx={t:(a,b)=>ru?a:b,esc,fmtTime:()=>'12:00',toast:()=>{},later:f=>setTimeout(f,0),dlg:o=>o,
      rpcCall:(method,params)=>(...args)=>{const q={method};(params||[]).forEach((k,i)=>{q[k]=args[i];});log.push(plain(q));return Promise.resolve((q.action==='servers_get'||q.part==='servers')?fixture:{done:true});}};
    const box={baseclass:{extend:o=>o},setTimeout,Promise};vm.createContext(box);
    const api=vm.runInContext('(function(){'+src.replace(/^\/\/.*\n'use strict';\n'require baseclass';\n/m,'')+'})()',box).create(Object.assign(ctx,{ownStatus:()=>Promise.resolve({})}));
    assert.equal(typeof api.mount,'function',lang+' the module mounts into the page');
    let views=[];await api.mount(null,null,{onView:v=>views.push(v)},'srv');
    const h=api._t.html();
    for(const w of ru?['Как идёт перебор','Сейчас','Линии на WireGuard','Серверы WireGuard','Серверы OpenVPN','Сначала самые быстрые','По моему порядку','Все страны','Отменить всё','+ Добавить сервер','Загрузить файлы (.conf, .ovpn, .zip)','Обновить из GL','Поменять местами','Состав и страны…']:
      ['How the walk goes','Now','Lines on WireGuard','Servers WireGuard','Servers OpenVPN','Fastest first','My order','All countries','Undo all','+ Add a server','Load files (.conf, .ovpn, .zip)','Update from GL','Swap','Members and countries…'])
      assert(strip(h).includes(w),lang+' the mockup part «'+w+'»');
    for(const w of ru?['несёт трафик','проверен: отвечает','не проверен','пауза после отказа','проверен: не отвечает','выключен вами']:['carries traffic','checked: answers','not checked','paused after a failure','checked: no answer','switched off by you'])
      assert(strip(h).includes(w),lang+' server state «'+w+'» (the mockup states)');
    assert(h.includes(ru?'Поиск: имя, адрес':'Search: name, address'),lang+' the search field');
    assert((h.match(/data-sv="pin"/g)||[]).length>=6&&(h.match(/data-sv="del"/g)||[]).length>=6,lang+' priority «1-й» and delete on every server');
    assert((h.match(/class="tg"/g)||[]).length>=7,lang+' the on/off switch per server and per lane card');
    assert(/data-sv="f" data-p="wg" data-k="c"/.test(h)&&/data-sv="f" data-p="wg" data-k="s"/.test(h),lang+' the country and state filters');
    assert(h.includes('data-hold-card="c1"')&&h.includes('data-hold-card="c2"')&&/data-sv="hold" data-l="c1"/.test(h),lang+' «Держать страну» on the line cards');
    const order=plain(api._t.shown('wg'));assert.deepEqual(order.slice(0,2).sort(),['s5','s6'],lang+' working on top: '+order.join(','));assert.equal(order[order.length-1],'s1',lang+' switched off at the bottom');
    api._t.run('view',{v:'rules'});assert.deepEqual(views,['rules'],lang+' a link inside the page switches the sub-page of the settings');
  }
}
console.log('PASS: «Серверы и линии» = the mockup page mounted in the settings: states, switches, priority, delete, filters, order, hold on the card, working first');
})().catch(e=>{console.error(e);process.exit(1);});
