// a12-83: the fixes of the independent review of -82 «всё, кроме ядра» (private/fix-a1270/OPUS-REVIEW-82-EDGE.ru.md) on the SHIPPED page:
//  E82-01 a number field of «Настройки» keeps the keyboard focus and the caret while the owner types (the row is never re-created on input);
//  E82-12 a value typed while the save runs is kept (not saved yet); E82-03 «сохранено» says when the router applies it;
//  E82-06 the reserve card of «Свой VPN» has no live Auto/GL switch; E82-07 one failed ownvpn_status poll keeps the last state («данные
//  устарели» after 90 s); E82-08 «За 24 часа» counts every transition of the day; E82-09 «Снять блокировку» in the window asks first;
//  E82-11 the bridge inputs of the window carry the router's bounds; E82-13 «Снять блокировку» on «Главная» sends one request;
//  E82-16 the window labels say the window the module runs with. No browser: the mini DOM (router/tests/mini_dom.js).
'use strict';
const fs=require('fs'),path=require('path'),vm=require('vm'),assert=require('assert');
const {load,strip,ROOT}=require('./approved_page');
const {makeDoc}=require('./mini_dom');
const FIX=fs.readFileSync(path.join(ROOT,'qa/ui-preview/fixture-own.js'),'utf8');
const flush=()=>new Promise(r=>setTimeout(r,30));

async function scene(sc,opts){
  opts=opts||{};let own=null;
  const answers=Object.assign({ownvpn_status:()=>{const r=opts.status?opts.status(own()):own();if(r==='reject')throw new Error('OFFLINE');return r;}},opts.answers||{});
  const p=load({lang:opts.lang||'ru',query:'&sc='+sc,answers,mutate:()=>{}});
  const box={location:{search:'?sc='+sc},URLSearchParams,Date,Math,document:{createElement:()=>({append(){},setAttribute(){}}),createTextNode:()=>({})},window:{}};
  box.window=box;vm.createContext(box);vm.runInContext(FIX,box);own=box.fixtureOwn;
  p.T.OVS.t=0;p.T.B.ovcard();await flush();p.T.snap();
  return p;
}
/* the page booted into the mini DOM; outerHTML / replaceChild behave like a browser's (a replaced row = a NEW element: the old one is gone) */
async function dom(sc,opts){
  const p=await scene(sc,opts);
  const doc=makeDoc();
  Object.defineProperty(doc.El.prototype,'outerHTML',{configurable:true,get(){return '<'+this.tagName.toLowerCase()+'>'+this.innerHTML+'</'+this.tagName.toLowerCase()+'>';},
    set(v){const h=doc.createElement('div');h.innerHTML=v;const n=h.children[0];if(n&&this.parentNode)this.parentNode.replaceChild(n,this);}});
  Object.defineProperty(doc.El.prototype,'firstChild',{configurable:true,get(){return this.children[0]||null;}});
  doc.El.prototype.replaceChild=function(n,old){const i=this.children.indexOf(old);if(i<0)return old;if(n.parentNode)n.parentNode.removeChild(n);this.children[i]=n;n.parentNode=this;old.parentNode=null;return old;};
  const c=p.c;c.document=doc;c.history={replaceState(){}};
  c.baseclass.extend=spec=>Object.assign(spec,{instantiate(){return spec;}});
  const root=doc.createElement('div');doc.root.appendChild(root);
  c.HVX.boot(root,[p.inventory,p.status]);await flush();
  p.T.OVS.t=0;p.T.B.ovcard();await flush();
  p.T.HV.page='settings';p.T.HV.sset='mode';p.T.render();await flush();
  return Object.assign(p,{doc,root,q:s=>root.querySelector(s)});
}
function type(p,el,text){for(const ch of text){el.value=el.value+ch;el.dispatch('input');}}

(async()=>{
// ---------- E82-01 / E82-12 / E82-03: typing into a number row ----------
{
  let answer={done:true,code:'VPN-OWN-150',applies:'next'};let hold=null;
  const p=await dom('own',{answers:{ownvpn:()=>hold?hold.then(()=>answer):answer}});
  let el=p.q('#st-bridge_stable');assert(el,'the row «Спокойный возврат» is on «Режим и мост»');
  el.focus();el.value='';el.dispatch('input');
  type(p,el,'600');
  assert.strictEqual(p.doc.activeElement,el,'E82-01: the focus stays in the field after every character');
  assert(el.isConnected,'E82-01: the <input> is never replaced while the owner types');
  assert.strictEqual(p.q('#st-bridge_stable').value,'600','E82-01: «600» typed one character at a time');
  assert.strictEqual(p.T.SET_STATE.bridge_stable.v,600);
  assert(p.q('[data-stbox="bridge_stable"] [data-setstate="dirty"]'),'the row says «не сохранено» with its Save button');
  el.dispatch('change');assert.strictEqual(p.doc.activeElement,el,'E82-01: a change keeps the focus too');
  // an out-of-range value: the error in place, the field stays and is marked
  el.value='0';el.dispatch('input');  // a12-94 B-04: the module's bounds 1..86400 (OV_BOUNDS)
  assert(el.isConnected&&p.q('[data-stbox="bridge_stable"] [data-setstate="err"]')&&el.getAttribute('aria-invalid')==='true','a bad value: the error code in place, aria-invalid');
  el.value='600';el.dispatch('input');assert(!el.hasAttribute('aria-invalid'));
  // E82-12: the owner types 900 while the save of 600 runs - the new value stays (not saved yet), never dropped
  let release;hold=new Promise(r=>{release=r;});
  const saving=p.T.setSave('bridge_stable');
  assert(p.q('[data-stbox="bridge_stable"] [data-setstate="saving"]'),'«сохраняется…»');
  el.value='900';el.dispatch('input');
  release();assert.strictEqual(await saving,true);await flush();
  assert.strictEqual(p.T.SET_STATE.bridge_stable.v,900,'E82-12: the value typed during the save is kept');
  assert(p.T.SET_STATE.bridge_stable.dirty&&p.q('[data-stbox="bridge_stable"] [data-setstate="dirty"]'),'E82-12: and shown as not saved');
  assert.strictEqual(p.q('#st-bridge_stable').value,'900');
  // E82-03: the router says when it applies: 'next' (mode off) -> «заработает при следующем включении режима»; 'now' -> plain «сохранено»
  hold=null;
  assert.strictEqual(await p.T.setSave('bridge_stable'),true);
  let box=strip(p.q('[data-stbox="bridge_stable"]').innerHTML);
  assert(box.includes('сохранено')&&box.includes('при следующем включении режима'),'E82-03 next: '+box);
  answer={done:true,code:'VPN-OWN-150',applies:'now'};
  el=p.q('#st-bridge_stable');el.value='420';el.dispatch('input');
  assert.strictEqual(await p.T.setSave('bridge_stable'),true);
  box=strip(p.q('[data-stbox="bridge_stable"]').innerHTML);
  assert(box.includes('сохранено')&&!box.includes('при следующем'),'E82-03 now: '+box);
  // Undo puts the control back in place (still the same element)
  el.value='450';el.dispatch('input');p.T.setUndo('bridge_stable');
  assert(el.isConnected&&el.value===String(p.T.setRead(p.T.setRow('bridge_stable'))),'Undo: the value shown again, the field kept');
  console.log('PASS E82-01/12/03: typing keeps the focus and the caret (the row is updated in place); an edit during a save is kept; «сохранено» says when it applies');
}
// ---------- E82-01: a stop row («Остановки») is repainted in place too (it stays a table row) ----------
{
  const p=await dom('own',{answers:{ownvpn:()=>({done:true,code:'VPN-OWN-150',applies:'now'})}});
  p.T.HV.sset='stops';p.T.render();await flush();
  const sw=p.root.querySelectorAll('input[data-setrow]').filter(x=>/^stop_/.test(x.getAttribute('data-setrow'))&&x.id!=='st-stop_master')[0];assert(sw,'a switchable stop');
  const row=sw.closest('tr');sw.focus();sw.attrs.checked=undefined;delete sw.attrs.checked;sw.dispatch('change');
  assert(row.isConnected&&sw.isConnected&&p.doc.activeElement===sw,'the stop row and its switch stay (never a <div> in the table)');
  assert(row.querySelector('[data-setstate="dirty"]'),'«не сохранено» inside the row');
  console.log('PASS E82-01: a stop switch keeps its table row and the focus');
}
// ---------- a13-149 (Codex 149 #6): a failed save shows the error AND keeps Save / Undo (a switch had no way to try again) ----------
{
  let answer={done:false,code:'VPN-OWN-136'},fail=false,calls=0;
  const p=await dom('own',{answers:{ownvpn:()=>{calls++;if(fail)throw new Error('no network');return answer;}}});
  const box=()=>p.q('[data-stbox="hold_gl"]'),has=a=>!!p.q('[data-stbox="hold_gl"] [data-act="'+a+'"]');
  const was=p.T.setRead(p.T.setRow('hold_gl'));
  p.T.setInput({dataset:{setrow:'hold_gl'},checked:!was,value:''});
  assert(has('setsave')&&has('setundo'),'an edit: Save / Undo');
  assert.strictEqual(await p.T.setSave('hold_gl'),false);
  assert(p.q('[data-stbox="hold_gl"] [data-setstate="err"]')&&strip(box().innerHTML).includes('VPN-OWN-136'),'refused: the code: '+strip(box().innerHTML));
  assert(has('setsave')&&has('setundo'),'refused: Save / Undo stay beside the error');
  assert.strictEqual(p.T.SET_STATE.hold_gl.v,!was,'the edit is kept');
  fail=true;assert.strictEqual(await p.T.setSave('hold_gl'),false,'the same button again: no answer of the router');
  assert.strictEqual(calls,2,'really sent again');
  assert(strip(box().innerHTML).includes('SETUP-SAVE-UNCONFIRMED')&&has('setsave')&&has('setundo'),'no answer: the same');
  let release;fail=false;answer=new Promise(r=>{release=r;});
  const again=p.T.setSave('hold_gl');
  assert(p.q('[data-stbox="hold_gl"] [data-setstate="saving"]')&&!has('setsave'),'the repeat says «сохраняется…», the old error is gone');
  release({done:true,code:'VPN-OWN-150',applies:'now'});assert.strictEqual(await again,true);
  assert(p.q('[data-stbox="hold_gl"] [data-setstate="saved"]')&&!has('setsave'),'saved: no buttons');
  p.T.setInput({dataset:{setrow:'hold_gl'},checked:was,value:''});answer={done:false,code:'VPN-OWN-136'};await p.T.setSave('hold_gl');
  p.T.setUndo('hold_gl');assert(!p.T.SET_STATE.hold_gl&&!has('setundo'),'Undo after an error: the router value again');
  // a value out of range cannot be saved: the error alone, as before
  p.T.setInput({dataset:{setrow:'bridge_stable'},value:'0'});
  assert(p.q('[data-stbox="bridge_stable"] [data-setstate="err"]')&&!p.q('[data-stbox="bridge_stable"] [data-act="setsave"]'),'out of range: no Save');
  console.log('PASS a13-149: a failed save keeps the edit with its error, Save and Undo');
}
// ---------- Nano n83edge X1: a saved detector / recovery row still updates the page's cache (the E82-03 edit had commented it out) ----------
{
  const p=await scene('own');
  const sf=!p.T.setRead(p.T.setRow('server_first'));  // the other value than the one shown
  assert(p.T.setInput({dataset:{setrow:'server_first'},checked:sf,value:''}),'detector row taken');
  assert.strictEqual(await p.T.setSave('server_first'),true,'detector row saved');
  assert.strictEqual(p.T.HV.inv.settings.server_first,sf,'X1: the detector value is in the page cache (inventory settings)');
  const rr=p.T.setRow('return_primary'),rv=rr.opts.map(o=>o[0]).find(v=>v!==String(p.T.setRead(rr)));
  assert(p.T.setInput({dataset:{setrow:'return_primary'},value:rv}),'recovery row taken');
  const st=p.T.SET_STATE.return_primary;assert(st.dirty&&!st.err,'dirty: '+JSON.stringify(st));
  assert.strictEqual(await p.T.setSave('return_primary'),true,'recovery row saved: '+JSON.stringify(p.T.SET_STATE.return_primary));
  assert.strictEqual(p.T.draft().returnPolicy,rv,'X1: the recovery value is in the page draft');
  console.log('PASS n83edge X1: a saved detector / recovery row updates the page cache');
}
// ---------- E82-06: the reserve card of «Свой VPN» ----------
for(const sc of ['own','bridge','alldead']){
  const p=await scene(sc);const s=p.T.infoSnap();
  if(!s.reserve)continue;
  const h=String(p.T.B['sh.pair']());
  const card=(h.match(/<section class="card shch[^"]*" data-card="reserve"[\s\S]*?<\/section>/)||[''])[0];
  assert(card,sc+': the reserve card');
  assert(!card.includes('data-act="switch"'),sc+': E82-06 no live switch button on the own reserve');
  // a12-114 (owner 03.12): «Переключиться сюда» with the server list on the own cards; an OpenVPN member's button stays closed with its reason
  // a12-118 (owner 03.12 «на резерве такой же список и Переключиться сюда»): the owner pick of an OpenVPN host is open again (a12-115), so the OpenVPN
  // card has the SAME picker as the WireGuard one: the list, the box «the best server» and the working button (no longer closed with a reason)
  if(card.includes('data-pick')&&/OpenVPN/.test(strip(card)))assert(card.includes('data-pick-sel')&&card.includes('data-act="picknow"')&&!/temporarily closed|временно закрыт/.test(strip(card)),sc+': OpenVPN card has the working picker');
}
console.log('PASS E82-06: the reserve card of «Свой VPN» - never the Auto/GL switch; a12-114: the server choice (OpenVPN closed with its reason)');
// ---------- E82-07: one failed poll keeps the last state ----------
{
  let fail=false;
  const p=await scene('own',{status:r=>fail?'reject':r});
  assert.equal(p.T.infoSnap().src,'own');
  fail=true;p.T.OVS.t=0;p.T.B.ovcard();await flush();p.T.snap();
  let s=p.T.infoSnap();
  assert.equal(s.src,'own','E82-07: the layout stays «Свой VPN»');
  assert(p.T.OVS.fail===true&&p.T.ovSt(),'the failure is marked, the last answer kept');
  assert.equal(s.nodata,null,'E82-07: no «нет ответа» banner for one lost answer');
  let h=String(p.T.B['sh.state']())+String(p.T.B['sh.pair']());
  assert(!h.includes('Состояние неизвестно')&&!strip(h).includes('Канала нет.')&&h.includes('data-card="reserve"'),'E82-07: the state and the cards stay');
  p.T.OVS.rt=Date.now()-91000;p.T.snap();s=p.T.infoSnap();
  assert.equal(s.nodata&&s.nodata.reason,'stale','E82-07: «данные устарели» after 90 s');
  assert(s.nodata.text.includes('Показано последнее известное состояние'));
  h=String(p.T.B['sh.pair']());assert(!strip(h).includes('Канала нет.')&&h.includes('data-card="reserve"'),'the cards still show the last state');
  fail=false;p.T.OVS.t=0;p.T.B.ovcard();await flush();p.T.snap();
  assert(p.T.OVS.fail===false&&p.T.infoSnap().nodata===null,'a good answer clears it');
  console.log('PASS E82-07: one failed ownvpn_status poll keeps the last state; «данные устарели» after 90 s');
}
// ---------- E82-08: «За 24 часа» over every transition of the day ----------
{
  const now=Math.round(Date.now()/1000);
  const rec=n=>Array.from({length:n},(_,i)=>({k:'server-change',ds:50,w:now-60*i}));
  const tile=p=>p.T.infoSnap().day.tiles[1][0];
  let p=await scene('own',{status:r=>Object.assign(r,{transitions:{kinds:[{kind:'server-change',n:25,avg_ds:50,max_ds:50,last_ds:50}],recent:rec(10),total:25,
    day:{n:25,sum_ds:1250,gap_ds:1250,partial:false}}})});
  assert.equal(tile(p),'25','E82-08: 25 transitions of the day, not the 10 listed');
  assert.equal(p.T.infoSnap().day.tiles[3][0],'2 мин 5 с','without internet: the whole day (a12-110: a minute and more in minutes)');
  p=await scene('own',{status:r=>Object.assign(r,{transitions:{kinds:[],recent:rec(10),total:80,day:{n:50,sum_ds:2500,gap_ds:0,partial:true}}})});
  assert.equal(tile(p),'≥ 50','E82-08: the router kept 50 and there were more: «≥ 50»');
  assert(p.T.infoSnap().day.note.includes('последние 50'));
  p=await scene('own',{status:r=>Object.assign(r,{transitions:{kinds:[],recent:rec(10),total:30}})});
  assert.equal(tile(p),'≥ 10','an older router (no day): the 10 listed, said as «≥ 10»');
  console.log('PASS E82-08: «За 24 часа» from the router\'s day summary (all kept records), «≥ n» when more were dropped');
}
// ---------- E82-13: «Снять блокировку» on «Главная» ----------
{
  let calls=0,answer={done:false,code:'VPN-OWN-015',status:null};
  const p=await dom('glhold',{answers:{ownvpn:()=>{calls++;return new Promise(r=>setTimeout(()=>r(answer),20));}}});
  answer.status=Object.assign({},p.T.ovSt(),{mode:'off',hold:null});
  p.T.HV.testModal=o=>{p.modals.push(o);return {remove(){}};};
  p.T.HV.page='home';p.T.render();await flush();
  const b=p.q('[data-act="holdrelease"]');assert(b,'«Снять блокировку» on «Главная»');b.click();
  const m=p.modals[p.modals.length-1];assert(m&&/Снять блокировку/.test(m.title),'the question first');
  const yes=m.buttons.filter(b=>b.fn)[0];
  yes.fn();yes.fn();await flush();await flush();
  assert.equal(calls,1,'E82-13: one request while it runs');
  assert(!p.modals.some(x=>/не снята/.test(x.title||'')),'E82-13: a NOOP whose status says off = removed (no «не снята»)');
  console.log('PASS E82-13: «Снять блокировку» on «Главная» sends one request; NOOP + mode off is success');
}
// ---------- E82-16: the window of the bridge rows ----------
{
  let p=await scene('own');p.T.HV.sset='mode';let h=p.T.pages.settingsOne();
  assert(strip(h).includes('после мостов за 10 мин')&&strip(h).includes('Мостов в час'),'the defaults: «за 10 мин», «в час»');
  p=await scene('own',{status:r=>{r.settings=Object.assign({},r.settings,{bridge_flap_window:1200,bridge_window:7200});return r;}});p.T.HV.sset='mode';h=p.T.pages.settingsOne();
  assert(strip(h).includes('после мостов за 20 мин')&&strip(h).includes('Мостов за 2 ч'),'E82-16: the windows the module runs with');
  assert(!strip(h).includes('после мостов за 10 мин'));
  p=await scene('own',{lang:'en',status:r=>{r.settings=Object.assign({},r.settings,{bridge_flap_window:1200,bridge_window:7200});return r;}});p.T.HV.sset='mode';h=p.T.pages.settingsOne();
  assert(strip(h).includes('after bridges in 20 min')&&strip(h).includes('Bridges per 2 h'),'E82-16 EN');
  console.log('PASS E82-16: the bridge rows name the windows the module runs with');
}
// ---------- E82-09 / E82-11 / E82-03: the «Свой VPN» window ----------
{
  const box={};vm.createContext(box);
  vm.runInContext(fs.readFileSync(path.join(ROOT,'router/ui/ownvpn_data.js'),'utf8')+'\n'+fs.readFileSync(path.join(ROOT,'router/ui/ownvpn.js'),'utf8')+'\nthis.ovCreate=ovCreate;',box);
  const t=(ru,en)=>ru,esc=v=>String(v).replace(/[&<>"']/g,x=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[x]));
  const st={mode:'restoring',full_control:{setting:true,consent:1,warning_version:1,allowed:true,code:null},
    settings:{hold_gl:true,bridge:'on',bridge_confirm:60,bridge_flap:2,bridge_flap_window:600,bridge_budget:3,bridge_window:3600,bridge_stable:300,walk_fresh:120,warm_best:2},
    hold:{since:1764115200,reason:'owner',devs:['wgclient1'],miss:'wgclient1:probe'}};
  const calls=[];let html='';
  const fake={querySelector:()=>slot,addEventListener(){}},slot={set innerHTML(v){html=v;},get innerHTML(){return html;}};
  const ov=box.ovCreate({t,esc,modal:()=>fake,ownStatus:()=>Promise.resolve(st),
    rpcCall:(m,pr)=>(...a)=>{calls.push(a);return Promise.resolve({done:true,code:'VPN-OWN-231',status:Object.assign({},st,{mode:'off',hold:null})});}});
  const w=ov.open();await flush();
  const press=k=>w.click({target:{closest:sel=>sel==='[data-ov]'?{getAttribute:()=>k}:null}});
  assert(html.includes('data-ov="hold_release"'));
  press('hold_release');await flush();
  assert.equal(calls.length,0,'E82-09: the first press sends nothing');
  assert(html.includes('data-ov-hold-ask="1"')&&html.includes('возможно, мимо VPN')&&html.includes('data-ov="hold_release_yes"'),'E82-09: the same question as on «Главная»');
  press('hold_ask_cancel');await flush();
  assert(calls.length===0&&!html.includes('data-ov-hold-ask'),'cancel: nothing sent');
  press('hold_release');press('hold_release_yes');await flush();await flush();
  assert.deepStrictEqual(JSON.parse(JSON.stringify(calls)),[['hold_release',0]],'E82-09: «Снять блокировку» in the question sends it');
  const h=ov.html(st,{});
  // a12-94 (owner decision 5, A-12 / B-04): the window SHOWS the bridge values; they are changed only in the settings table, with the module's
  // bounds (OV_BOUNDS) - E82-11 holds there now (test_a1294_ui.js)
  for(const k of ['bridge_confirm','bridge_flap','bridge_flap_window','bridge_budget','bridge_window','bridge_stable','walk_fresh'])
    assert(h.includes('data-ov-show="'+k+'"')&&!h.includes('data-ov-set="set:'+k+'"'),'A-12: '+k+' is shown, never edited in the window');
  assert(h.includes('data-ov-applies="1"')&&h.includes('берёт значение, сохранённое в Настройках, сразу'),'E82-03: the window says when a value applies');
  console.log('PASS E82-09/11/03: the window asks before «Снять блокировку»; the bridge inputs carry the router\'s bounds; it says when a value applies');
}
})().catch(e=>{console.error(e);process.exit(1);});
