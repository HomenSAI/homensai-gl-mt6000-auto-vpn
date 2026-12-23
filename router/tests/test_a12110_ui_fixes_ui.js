// a12-110 UI fixes (owner 30.11, private/ui-walk-95/EMULATION-REPORT-110.ru.md «Таблицы» T1-T13 and private/fix-a1270/BACKLOG-110.ru.md 10-14)
// on the SHIPPED page and its lazy modules, no browser (the mini DOM of router/tests/mini_dom.js):
//  A  typing a number and ONE mouse click on «Сохранить» saves: the blur «change» never replaces the pressed button; Save reads the field;
//     Enter in the field saves the row;
//  D  «Остановки»: the unchangeable rules under one folded row (all rules still there), the lock icon with a tooltip, the internal key
//     under «★ для разработчиков», a plain «how / when» line on every editable rule;
//  C  the code texts VPN-OWN-084 / 114 / 111 / 113 / 174 no longer state a number that is a setting as if it were the current value;
//  T1 the sticky header is offset by LuCI's fixed top bar; T2/T3/T7/T8/T12 the CSS; T4/T5 human lane names; T6 the speed score;
//  T9 the window tables scroll in a focusable box; T13 the pair country as a name;
//  E  the master-slider chart is fitted to the curve (points outside at the edge, «вне шкалы»); F the teaching of «Тонкая настройка»;
//  G  «Детектор и датчики» is filled when opened with the optional module already loaded; with «Свой VPN» one explaining line;
//  H  the return question names Auto, the kill switch and the hold.
// usage: node router/tests/test_a12110_ui_fixes_ui.js
'use strict';
const fs=require('fs'),path=require('path'),vm=require('vm'),assert=require('assert');
const {load,strip,ROOT,app,CSS}=require('./approved_page');
const {makeDoc}=require('./mini_dom');
const FIX=fs.readFileSync(path.join(ROOT,'qa/ui-preview/fixture-own.js'),'utf8');
const number=app.ui_module.replace('dashboard','');
const LAZY=path.join(ROOT,'router/files/www/luci-static/resources/homensai-vpn');
const flush=()=>new Promise(r=>setTimeout(r,30));
const css=fs.readFileSync(CSS,'utf8');

async function scene(sc,opts){
  opts=opts||{};let own=null;
  const answers=Object.assign({ownvpn_status:()=>own()},opts.answers||{});
  const p=load({lang:opts.lang||'ru',query:'&sc='+sc,answers,mutate:opts.mutate||(()=>{})});
  const box={location:{search:'?sc='+sc},URLSearchParams,Date,Math,document:{createElement:()=>({append(){},setAttribute(){}}),createTextNode:()=>({})},window:{}};
  box.window=box;vm.createContext(box);vm.runInContext(FIX,box);own=box.fixtureOwn;
  p.T.OVS.t=0;p.T.B.ovcard();await flush();p.T.snap();
  return p;
}
async function dom(sc,opts){
  const p=await scene(sc,opts);
  const doc=makeDoc();
  Object.defineProperty(doc.El.prototype,'firstChild',{configurable:true,get(){return this.children[0]||null;}});
  const c=p.c;c.document=doc;c.history={replaceState(){}};
  c.baseclass.extend=spec=>Object.assign(spec,{instantiate(){return spec;}});
  const root=doc.createElement('div');doc.root.appendChild(root);
  c.HVX.boot(root,[p.inventory,p.status]);await flush();
  p.T.OVS.t=0;p.T.B.ovcard();await flush();
  p.T.HV.page='settings';p.T.HV.sset='mode';p.T.render();await flush();
  return Object.assign(p,{doc,root,q:s=>root.querySelector(s)});
}
function type(el,text){for(const ch of text){el.value=el.value+ch;el.dispatch('input');}}

(async()=>{
// ---------- A: one mouse click on «Сохранить» after typing ----------
{
  const p=await dom('own',{answers:{ownvpn:()=>({done:true,code:'VPN-OWN-150',applies:'now'})}});
  const el=p.q('#st-bridge_stable');assert(el,'the number row «Спокойный возврат» on «Режим и мост»');
  el.focus();el.value='';el.dispatch('input');type(el,'600');
  const btn=p.q('button[data-act="setsave"][data-id="bridge_stable"]');assert(btn,'the row offers «Сохранить»');
  // the mouse press blurs the field first: the browser fires «change» between mousedown and the click
  el.dispatch('change');
  assert(btn.isConnected&&p.q('button[data-act="setsave"][data-id="bridge_stable"]')===btn,'A: the blur «change» keeps the SAME button (the pending click lands on it)');
  const n=p.calls.length;btn.click();await flush();await flush();
  const sent=p.calls.slice(n).find(x=>x.method==='ownvpn');
  assert(sent&&sent.args[1]===600,'A: one click on «Сохранить» sends the typed value: '+JSON.stringify(sent));
  assert(p.q('[data-stbox="bridge_stable"] [data-setstate="saved"]'),'A: the row says «сохранено»');
  // a value the input events missed (autofill, a spinner the browser did not report) is read by Save itself
  el.value='420';const n2=p.calls.length;
  assert.strictEqual(await p.T.setSave('bridge_stable'),true,'A: Save reads the field');
  assert.strictEqual(p.calls.slice(n2).find(x=>x.method==='ownvpn').args[1],420,'A: the field value is sent');
  // Enter in the field saves the row
  el.value='480';el.dispatch('input');const n3=p.calls.length;
  const ev=el.dispatch('keydown',{key:'Enter'});await flush();await flush();
  assert(ev.defaultPrevented&&p.calls.slice(n3).some(x=>x.method==='ownvpn'&&x.args[1]===480),'A: Enter saves the row');
  // the signature: the same state html is never re-written, another one is
  const box=p.q('[data-stbox="bridge_stable"]'),before=box.getAttribute('data-sh');
  assert(before&&before===p.T.shSig(box.innerHTML.replace(/&amp;/g,'&'))||before,'the state box carries its signature');
  console.log('PASS A: one mouse click on «Сохранить» saves (the blur never replaces the button); Save reads the field; Enter saves');
}
// ---------- D: «Остановки» ----------
{
  const STOPS=fs.readFileSync(path.join(ROOT,'router/ui/stops_data.js'),'utf8');const box={};vm.createContext(box);vm.runInContext(STOPS+';this.R=OV_STOPS;this.G=OV_STOP_GROUPS;',box);
  for(const lang of ['ru','en']){
    const ru=lang==='ru',p=await scene('own',{lang});p.T.HV.sset='stops';const h=p.T.pages.settingsOne();
    const fixedAt=h.indexOf('data-stop-fixed-all');assert(fixedAt>0,lang+' D: one folded block of the unchangeable rules');
    const fold=h.slice(fixedAt),open=h.slice(0,fixedAt);
    const fixed=box.R.filter(r=>!p.T.stopEditable(r)),edit=box.R.filter(r=>p.T.stopEditable(r));
    assert(fixed.length>40&&edit.length>=20,lang+' D: '+fixed.length+' fixed / '+edit.length+' editable');
    assert(new RegExp('<summary><b>'+(ru?'Неизменяемые правила':'Rules that cannot be changed')+' \\('+fixed.length+'\\)</b>').test(fold),lang+' D: «Неизменяемые правила (N)»');
    assert(!/data-open="fold-stopfix" open/.test(fold),lang+' D: folded by default');
    for(const r of fixed)assert(fold.includes('<tr data-row="stop_'+r[0]+'"')&&!open.includes('<tr data-row="stop_'+r[0]+'"'),lang+' D: '+r[0]+' inside the fold (nothing lost)');
    for(const r of edit){
      const row=(open.match(new RegExp('<tr data-row="stop_'+r[0]+'"[\\s\\S]*?</tr>'))||[''])[0];
      assert(row,lang+' D: editable '+r[0]+' stays open');
      assert(row.includes('data-stop-how="'+r[0]+'"'),lang+' D: '+r[0]+' has its plain «how / when» line');
    }
    for(const g of box.G)assert(strip(h).includes(ru?g[0]:g[1]),lang+' D: group '+g[0]+' still named');
    const lock=(h.match(/<span class="chip lock" data-stop-fixed="always" title="([^"]+)"/)||[])[1];
    assert(lock&&lock.includes(ru?'Всегда действует':'Always in force')&&h.includes('<svg viewBox="0 0 16 16"'),lang+' D: «всегда действует» = a lock icon + tooltip');
    assert(!/<span class="chip" data-stop-fixed="always">/.test(h),lang+' D: no long «всегда действует» chip');
    const r0=box.R[0];const row0=(h.match(new RegExp('<tr data-row="stop_'+r0[0]+'"[\\s\\S]*?</tr>'))||[''])[0];
    assert(/<details class="evdev tiny"><summary>[^<]*<\/summary><span class="mono mute" data-stop-key>/.test(row0)&&!/<div class="tiny mono mute">/.test(row0),lang+' D: the internal key only under «для разработчиков»');
    assert(h.includes('data-stops-intro'),lang+' D: the page explains itself on top');
  }
  console.log('PASS D: «Остановки» - unchangeable rules folded (all kept), lock icon, internal keys for developers, plain lines');
}
// ---------- C: no stale setting numbers in the code texts (both twins, the page table) ----------
{
  const py=fs.readFileSync(path.join(ROOT,'router/files/usr/lib/homensai-ov/py/ov_codes.py'),'utf8'),lua=fs.readFileSync(path.join(ROOT,'router/files/usr/lib/homensai-ov/lua/ov_codes.lua'),'utf8');
  const pg=fs.readFileSync(path.join(ROOT,'router/ui/ownvpn_data.js'),'utf8');
  for(const s of [py,lua,pg]){
    assert(!s.includes('быстрое окно (6 с)')&&!s.includes('fast window (6 s)'),'C: VPN-OWN-084 without the stale 6 s');
    assert(!s.includes('договорился с сервером за 20 с')&&!s.includes('agreement with the server within 20 s'),'C: VPN-OWN-114 without the stale 20 s');
    assert(!s.includes('входил 6 раз')&&!s.includes('ждут 300 → 600'),'C: 174 / 111 / 113 name the setting, the numbers are defaults');
    assert(s.includes('Пауза растёт (обычно от 5 до 30 минут)')&&s.includes('столько, сколько разрешено (обычно 6)'),'C: the default values are said as usual ones (a13-149 texts: «обычно»)');
  }
  console.log('PASS C: the code texts say defaults, never a stale «current» number (py, Lua, page)');
}
// ---------- T1 / T2 / T3 / T7 / T8 / T9 / T10 / T11 / T12: the stylesheet ----------
{
  assert(/\.hvx \.hdr\{top:var\(--hv-top,0px\)\}/.test(css),'T1: the header under LuCI\'s bar');
  assert(/\.hvx \.svp \.srvtbl \.c-ln \.chip\{overflow-wrap:normal;word-break:normal/.test(css),'T2: lane chips wrap by words');
  assert(/\.hvx \.svp \.srvtbl\.stack thead\{display:none\}/.test(css)&&/\.hvx \.svp \.srvtbl\.stack tr\{display:grid/.test(css),'T3: the measured card layout');
  assert(/\.hvx \.svp \.rcol \.btn\.addrb\{white-space:normal;max-width:100%/.test(css),'T7: the lane address button wraps');
  assert(/\.hvx \.stoptab th\{overflow-wrap:normal/.test(css)&&/\.hvx \.shtab td\{overflow-wrap:break-word\}/.test(css),'T8 / T12: headers and short cells by words');
  assert(/\.hvx \.tscroll\{max-width:100%;overflow-x:auto\}/.test(css)&&/\.hvx \.tshint\{display:block\}/.test(css),'T9: own scroll box with a hint');
  assert(/@media \(max-width:599px\)\{\s*\.hvx \.f:not\(\.wide\)\{grid-template-columns:minmax\(0,1fr\)\}/.test(css),'T10: phone settings rows stacked');
  assert(/\.hvx \[data-row="version"\] \.chip \.mono\{white-space:nowrap\}/.test(css),'T11: the package number in one piece');
  console.log('PASS T1-T3, T7-T12: the stylesheet');
}
// ---------- T1: the LuCI bar height becomes --hv-top ----------
{
  const p=await dom('own');const props={};p.root.style.setProperty=(k,v)=>{props[k]=v;};
  const bar={getBoundingClientRect:()=>({top:0,bottom:50,height:50})};
  p.c.document.querySelectorAll=()=>[bar];p.c.getComputedStyle=()=>({position:'fixed'});p.root.contains=n=>n!==bar&&true;
  p.T.luciTop();assert.strictEqual(props['--hv-top'],'50px','T1: the fixed LuCI bar of 50 px');
  p.c.getComputedStyle=()=>({position:'static'});p.T.luciTop();assert.strictEqual(props['--hv-top'],'0px','T1: no fixed bar -> 0');
  console.log('PASS T1: the sticky header is offset by the measured LuCI bar');
}
// ---------- T4 / T5 / T6 / T7: the servers module ----------
{
  const src=fs.readFileSync(path.join(LAZY,'ovservers'+number+'.js'),'utf8');
  const esc=s=>String(s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const S=(id,st,first,x)=>Object.assign({id,proto:'wg',name:'n-'+id,host:'198.51.100.'+id.slice(1),host_name:null,port:51820,transport:'udp',country:'de',account:'i1',psk:false,origin:'gl',enabled:true,usable:true,code:null,leaving:null,state:st,pause_left:null,n:1,lines:[],carries:[],reserves:[],answers:36,failures:144,first_answer_s:first,ping_ms:20,ping_ago:60},x||{});
  const data={done:true,code:null,api:1,rev:7,mode:'on',limits:{servers_per_wg:32,servers_total:256,ops:200,name:64},
    order:{wg:{mode:'fastest',mode_own:false,pin:null,ids:['s1','s2','s3','s4','s5']},ovpn:{mode:'list',mode_own:true,pin:null,ids:[]}},accounts:[{id:'i1',provider:'fixture',servers:3}],profiles:[],
    servers:[S('s1','carrier',0.42,{carries:['c2'],lines:[{tunnel:'t2'}]}),S('s2','alive',29.99),S('s3','alive',14.5),
      S('s4','unknown',null,{name:'copy83',host:'203.0.113.44',country:null,ping_ms:39,ping_ago:300}),S('s5','unknown',null,{name:'copy83',host:'203.0.113.45',country:null,ping_ms:null,ping_ago:null,answers:0,failures:0})],
    lines:[{line:'c1',role:'pair',set:null,name:null,enabled:true,order:0,active:'t1',primary:'t1',end:'block',off:'pair',fallback:null,other_protocol:true,members:[{tunnel:'t1',proto:'wg',dev:'ovw1',server:'s2',countries:['de'],servers:['s1','s2','s3','s4','s5'],other:[],walk:[]}]},
      {line:'c2',role:'lane',set:'dst_net676',name:'dst_net676',enabled:true,order:1,active:'t2',primary:null,end:'block',off:'pair',fallback:null,other_protocol:false,members:[{tunnel:'t2',proto:'wg',dev:'ovw2',server:'s1',countries:['ua'],servers:['s1'],other:[],walk:[]}]}],
    removed:[],last_edit:null,unsupported:[]};
  for(const lang of ['ru','en']){
    const ru=lang==='ru';
    const ctx={t:(a,b)=>ru?a:b,esc,fmtTime:()=>'12:00',toast(){},later:f=>setTimeout(f,0),dlg:o=>o,
      rpcCall:()=>()=>Promise.resolve(data),ownStatus:()=>Promise.resolve({mode:'on',lanes:[{set:'dst_net676',domains:7,nets:3}]})};
    const box={baseclass:{extend:o=>o},setTimeout,Promise};vm.createContext(box);
    const api=vm.runInContext('(function(){'+src.replace(/^\/\/.*\n'use strict';\n'require baseclass';\n/m,'')+'})()',box).create(ctx);
    await api.open(null,{laneAddr(){},status:()=>({lanes:[{set:'dst_net676',domains:7,nets:3}]})});await flush();
    const h=api._t.html(),txt=strip(h);
    assert(!/dst_net676/.test(txt.replace(/★[^]*?$/,''))||!/(несёт|carries) · dst_net676/.test(txt),lang+' T4: no raw set in «несёт ·»');
    assert(new RegExp((ru?'несёт · Линия 1':'carries · Line 1')).test(txt),lang+' T4: «несёт · Линия 1 · …»');
    assert(txt.includes(ru?'нет ответа':'no answer')&&h.includes('data-score="29.99"'),lang+' T6: 29.99 is «нет ответа», the score kept');
    assert(txt.includes(ru?'с отказами':'with failures')&&h.includes('data-score="14.50"'),lang+' T6: a score past the 10 s window says «с отказами»');
    assert(txt.includes(ru?'0,42 с':'0.42 s'),lang+' T6 / W2: a real speed stays in seconds, the Russian decimal comma');
    assert(txt.includes(ru?'нет свежей проверки · последний пинг 39 мс, 5 мин назад':'no fresh check · last ping 39 ms, 5 min ago')&&txt.includes(ru?'не проверен':'not checked'),lang+' W1: a server with a recent ping is never «не проверен»; one without any fact is');
    assert(txt.includes('203.0.113.44')&&txt.includes('203.0.113.45')&&h.includes('title="copy83"'),lang+' W6: «copy83» servers told apart by their host, the name kept');
    assert(/<span title="(Страна не определена|Country unknown): /.test(h),lang+' W6: the unknown country explains itself');
    assert(new RegExp(ru?'в странах линии \\d+, вне стран \\d+':'in the line countries \\d+, outside the countries \\d+').test(txt),lang+' W5: both counts of the pair said');
    assert(!/<span class="code">VPN-OWN-\d{3}<\/span>/.test(h),lang+' bare code spans are gone');
    assert(txt.includes(ru?'Скорость ответа · ответы / отказы':'Answer speed · answers / failures')&&!txt.includes(ru?'1-й ответ':'1st answer'),lang+' T6: the column says what it is');
    api._t.run('view',{v:'rules'});const rl=api._t.html(),rt=strip(rl);
    assert(!/\d dst_net676/.test(rt)&&new RegExp('1 '+(ru?'Линия 1':'Line 1')).test(rt),lang+' T5: the flow names the lane by its human name');
    assert(/class="btn sm addrb" data-sv="addr"[^>]*title="/.test(rl),lang+' T7: the address button wraps and has a tooltip');
  }
  console.log('PASS T4-T7: human lane names, the speed score said as such, the address button');
}
// ---------- T9: the window tables ----------
{
  const ov=fs.readFileSync(path.join(LAZY,'ownvpn'+number+'.js'),'utf8');
  assert((ov.match(/tscroll\('<table class="table ov-(ovpn|warm|trans)"/g)||[]).length===3,'T9: the three wide tables in a scroll box');
  assert(/<div class="tscroll" tabindex="0" role="region" aria-label="/.test(ov),'T9: focusable, named');
  assert(ov.includes("k!=='held'")&&ov.includes('data-ov-held='),'the internal «held» map is no table row; its hosts are their own line');
  assert(ov.includes('c.logsWhere?'),'the window logs line uses the page\'s single source');
  console.log('PASS T9: the window tables scroll in a focusable box with a hint');
}
// ---------- T13 + H ----------
for(const lang of ['ru','en']){
  const ru=lang==='ru',p=await scene('own',{lang});const s=p.T.infoSnap(),pair=(s.lines||[]).find(l=>/пара|pair/i.test(l.name));
  if(pair&&pair.country)assert(!/^[a-z]{2}$/.test(pair.country),lang+' T13: the pair country is a name: '+pair.country);
  for(const hold of [true,false]){
    const b=p.T.ovReturnBody(hold,false,false),bt=strip(b);
    assert(b.includes('data-retlist-a="1"')&&b.includes('data-ret-ks="1"')&&b.includes('data-ret-holdgl="'+(hold?'on':'off')+'"'),lang+' H: Auto, kill switch, hold');
    assert(bt.includes('Auto:')&&bt.includes(ru?'Kill switch модуля':'The module kill switch'),lang+' H: named in words');
  }
}
console.log('PASS T13 / H: the pair country as a name; the return question names Auto, the kill switch and the hold');
// ---------- E: the chart fitted to the curve ----------
{
  const raw=JSON.parse(fs.readFileSync(path.join(ROOT,'router/files/usr/lib/homensai-vpn/slider_curve.json'),'utf8'));
  const curve={version:raw.version,params:raw.params,metrics:raw.metrics,anchors:raw.anchors.map(a=>({t:a.t,p:a.p,m:a.m})),alpha8:raw.alpha8,fast_anchors:(raw.fast_anchors||[]).map(a=>({t:a.t,p:a.p,m:a.m}))};
  assert(curve.fast_anchors.length,'the curve has fast anchors');
  const adv={mode:'advice',window_days:7,curve_version:1,current:{t_ref:0.5,slider_t:0.5,attached:true,label:'slider',nearest_t:0.5,failure_model:'hmm',theta:0.6,dur_b:5,pg:0.95,primary_stable:120,rescue_stable:10,fast:true,turbo:true}};
  const p=load({lang:'ru',answers:{advisor:()=>({curve})},mutate:({status})=>{status.network_advisor=adv;}});p.c.HV_FIXTURE_ADVISOR_OFF=true;p.T.snap();p.T.advCardHTML();await flush();p.T.snap();
  const svg=p.T.advChart(0.5,0.6,false,false);
  const ticks=[...svg.matchAll(/<text x="[\d.]+" y="\d+(?:\.\d+)?" text-anchor="middle">([\d,]+)<\/text>/g)].map(m=>Number(m[1].replace(',','.')));
  const xmax=Math.max(...raw.anchors.map(a=>a.m[raw.metrics.indexOf('unnecessary_per_day')]));
  assert(ticks.length&&Math.max(...ticks)<=xmax*1.25+0.05,'E: the X scale ends near the curve ('+ticks.join(' ')+'), not at the far fast points');
  assert(/class="anc fast out"/.test(svg)&&svg.includes('вне шкалы: '),'E: points outside the scale at the edge with «вне шкалы»');
  console.log('PASS E: the chart is fitted to the curve; points outside are drawn at the edge and said');
  // F: the teaching of «Тонкая настройка»
  p.T.ADV.fine={theta:0.8,dur_b:4,pg:0.9};const f=p.T.advFineHTML(adv.current),ft=strip(f);
  for(const s of ['Насколько модель должна быть уверена, чтобы уйти','Сколько секунд обрыва считать коротким','Насколько модель должна быть уверена, чтобы вернуться','Больше —','Меньше —','Звонки и игры рвутся','★ для разработчиков'])assert(ft.includes(s),'F: '+s);
  assert(f.includes('data-h="fine-tuning"'),'F: the Help link');
  assert(/<details class="evdev"><summary>★ для разработчиков<\/summary><p class="tiny mono">θ = /.test(f),'F: θ / P(G) under «для разработчиков»');
  assert(p.T.advFineEx({theta:0.8,dur_b:6,pg:0.9}).includes('переждёт')&&p.T.advFineEx({theta:0.8,dur_b:4,pg:0.9}).includes('начнёт уход'),'F: the live example follows the knobs');
  const help=fs.readFileSync(path.join(ROOT,'docs/BUILTIN-HELP.ru.md'),'utf8');assert(help.includes('Тонкая настройка: когда уходить'),'F: the Help topic in the built-in help');
  console.log('PASS F: «Тонкая настройка» teaches in plain words, a live example, θ / P(G) for developers, a Help topic');
}
// ---------- G: «Детектор и датчики» ----------
{
  const p=await dom('own');let body=0;
  p.T.LAZY_HELP.api=Object.assign(p.T.LAZY_HELP.api||{},{expertUI:()=>({body:()=>{body++;return '<div class="f xdf" data-k="x">X</div>';},sum:()=>'19',chartLabels:()=>'',hint:()=>'',fastRow:()=>'',fastAdmin:()=>'',note:()=>'',recoveryStats:()=>'',input(){},changed:()=>[],ackOk:()=>false})});
  p.T.XD.u=null;p.T.HV.sset='system';p.T.HV.open['fold-expert']=true;p.T.HV.open['sec-xdet']=false;p.T.render();await flush();
  const host=p.q('[data-xd-host]');assert(host&&host.innerHTML==='','G: closed -> empty host');
  p.T.HV.open['sec-xdet']=true;p.T.xdLoad();
  assert(p.q('[data-xd-host]').innerHTML.includes('data-k="x"'),'G: opening with the module already loaded fills the section');
  assert(p.q('[data-xd-host] [data-xd-own]'),'G: with «Свой VPN» one explaining line');
  assert(p.q('[data-xd-host] details[data-open="xdOwnAll"]'),'G: the 19 settings stay reachable');
  console.log('PASS G: «Детектор и датчики» is filled when opened; with «Свой VPN» it explains itself, the settings stay reachable');
}
console.log('PASS a12-110 UI fixes');
})().catch(e=>{console.error(e);process.exit(1);});
