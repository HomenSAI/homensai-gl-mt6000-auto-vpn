// «Экспериментальные настройки» / "Experimental settings" (owner rule 07.11.2026) on the SHIPPED files: the section is part of the
// Experiment page module exp<N>.js (router/ui/experimental.js, data = experiment_methods.json -> experimental_settings, the one
// source of truth); the main page carries only a link from Settings (Simple: expert group, Console: System tab). Every method
// offers "ours" / "scientific" with what the simulator predicted and what the router measured; a method linked to a catalogue
// experiment shows its state and the hours it needs from rpc experiment; rejected methods are greyed without a choice; saving
// uses the product's own RPCs (Auto-off ones first, a refusal writes nothing and is explained), never Auto start or terms.
'use strict';
const fs=require('fs'),path=require('path'),vm=require('vm'),assert=require('assert');
const {pageSource,ROOT,app,load}=require('./approved_page');
const number=app.ui_module.replace(/^dashboard/,'');
const moduleText=fs.readFileSync(path.join(ROOT,'router/files/www/luci-static/resources/homensai-vpn/exp'+number+'.js'),'utf8');
const catalogue=JSON.parse(fs.readFileSync(path.join(ROOT,'router/files/usr/lib/homensai-vpn/experiment_methods.json'),'utf8'));
const data=catalogue.experimental_settings;
const CYR=/[А-Яа-яЁё]/;
const SETTINGS={failure_model:'hmm',recovery_failures:3,recovery_successes:2,recovery_cooldown:60,recovery_min_dwell:60,recovery_return_policy:'healthy_primary',
  recovery_primary_successes:2,recovery_primary_stable:120,recovery_rescue_stable:10,recovery_flap_model:'double',retry_backoff:'fibonacci',probe_spread:true,
  reserve_probe_interval:0,heartbeat_quorum:false,parallel_recheck:false,slider_fast:false,slider_turbo:false,advisor_mode:'advice',advisor_window:7,
  cusum_trigger:false,rtt_watch:false,server_pick_model:'simple',response_metric:'icmp-8.8.8.8'};
function expReply(){return {v:1,now:1800000000,catalogue:{methods:catalogue.methods.map(m=>Object.assign({},m,{state:m.id==='consecutive'?'tested-worse':m.state,needed:{hours:m.id==='flap-halflife'?7100:593,source:'prior'}})),
  metrics:catalogue.metrics,alpha:0.05,power:0.8,baseline:{source:'prior'},curve:[],curve_about:'',durations:[3600],reports:[3600],telegram:[0]},experiment:null,report:null,live:null,runner:false,blockers:{shadow:[],live:[]}};}
function make(lang,opts){
  opts=opts||{};const calls=[],modals=[],toasts=[];let locale=lang||'ru';
  const t=(ru,en)=>locale==='en'?(en===undefined?ru:en):ru;
  const esc=s=>String(s==null?'':s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const settings=Object.assign({},SETTINGS,opts.settings||{});
  const answers=Object.assign({experiment:()=>expReply(),inventory:()=>opts.noInventory?{error:'RPC-INVENTORY-UNAVAILABLE'}:{settings,profiles:[],servers:[]},
    setup_recovery:()=>({saved:true}),setup_detector:()=>({saved:true}),setup_response:()=>({saved:true}),advisor_settings:()=>({saved:true,code:null})},opts.answers||{});
  const ctx={t,esc,toast:m=>toasts.push(m),modal:o=>{modals.push(o);return {};},
    rpcCall:(method,params)=>(...args)=>{calls.push({method,params,args});const a=answers[method];return Promise.resolve(a?a(args):{});}};
  const sandbox={console,Date,Math,JSON,Promise,Object,Array,Number,String,Boolean,isFinite,setInterval:()=>1,clearInterval(){},document:{hidden:false}};
  vm.createContext(sandbox);sandbox.baseclass={extend:o=>o};
  const mod=vm.runInContext('(function(){'+moduleText.replace(/^\/\/.*\n/,'')+'})()',sandbox);
  const api=mod.create(ctx);
  const host={innerHTML:'',isConnected:true,listeners:{},addEventListener(k,f){(this.listeners[k]=this.listeners[k]||[]).push(f);},querySelector(){return null;},querySelectorAll(){return [];},contains(){return true;}};
  return {api,XS:api._test.XS,host,calls,modals,toasts,setLang:l=>{locale=l;}};
}
const esc0=s=>String(s==null?'':s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
function strip(h){return String(h).replace(/<[^>]*>/g,' ').replace(/&#39;|&quot;|&amp;|&lt;|&gt;/g,' ').replace(/\s+/g,' ');}
const flush=()=>new Promise(r=>setTimeout(r,15));
const radio=(id,arm)=>({dataset:{xp:id},value:arm});
const writes=m=>m.calls.filter(c=>/^(setup_|advisor_|native_|auto_|terms|pair_|manual|experiment_)/.test(c.method));
async function mounted(lang,opts){const m=make(lang,opts);m.api.mount(m.host);await flush();return m;}

(async()=>{
// ---------- main page: only the link, the module carries everything ----------
{
  const src=pageSource(),bytes=Buffer.byteLength(src);
  assert(bytes<1256446*1.6/* owner 18.11: size bans lifted */,'main module '+bytes+' B within the bound');  // 49.1 %: see test_approved_ui.js
  assert(!src.includes('XS_DATA')&&!src.includes('xsCreate'),'section code and data stay in the optional module');
  const i=src.indexOf('function xsLink(');assert(i>=0);const link=Buffer.byteLength(src.slice(i,src.indexOf('\n',i)));
  assert(link<200,'the link helper stays tiny: '+link+' B');
  const P=load({});P.T.snap();
  // a12-82 (owner 26.11 decision 26, rewritten): one folded block at the bottom of Settings, the count = the settings folded as not used
  const st=P.T.pages.settings();
  assert(/data-open="fold-exp"><summary><b>Экспериментальные настройки \(\d+\)<\/b> — не используются/.test(st),'Settings -> «Экспериментальные настройки (N) — не используются»');
  assert(/var XS_DATA=/.test(moduleText)&&moduleText.includes('function xsCreate('),'the Experiment module carries the section');
  const embedded=JSON.parse(moduleText.match(/var XS_DATA=(.*);$/m)[1]);
  assert.deepEqual(embedded,data,'the module embeds exactly experiment_methods.json -> experimental_settings');
  console.log('PASS: main module '+bytes+' B (link helper '+link+' B); the section lives in exp'+number+'.js ('+Buffer.byteLength(moduleText)+' B) with '+data.methods.length+' methods');
}

// ---------- rendering on the Experiment page ----------
for(const lang of ['ru','en']){
  const m=await mounted(lang),html=m.host.innerHTML,text=strip(html);
  assert(html.includes('id="xs"')&&html.includes('class="gold ex-page"'),'the section follows the Experiment page grid');
  assert.equal((html.match(/data-xpm="/g)||[]).length,data.methods.length,'one card per method');
  for(const x of data.methods){
    const at=html.indexOf('data-xpm="'+x.id+'"'),card=html.slice(at,html.indexOf('data-xpm="',at+12)>0?html.indexOf('data-xpm="',at+12):html.length);
    assert(html.includes('<div class="gold xpm'+(x.status==='rejected'?' rej':'')+'" data-xpm="'+x.id+'"'),x.id+': golden-grid row');
    const toggle=x.status==='experimental'&&x.save.rpc!=='none';
    assert.equal((card.match(/type="radio"/g)||[]).length,toggle?2:0,x.id+': two-way choice only where it can be saved here');
    assert(card.includes('data-act="help" data-h="experimental-settings"'),x.id+' links the Help topic');
    if(x.experiment)assert(/Опыт на этом роутере|Experiment on this router/.test(strip(card)),x.id+' shows its catalogue experiment');
    // owner rule 08.11.2026: plain name, science, short description and what it changes, never only a code (code small and grey)
    const c=data.cards.find(k=>k.id===x.card),ct=strip(card),plain=s=>strip(esc0(s));
    assert(c&&ct.includes(plain(c.name[lang]))&&ct.includes(plain(c.science[lang]))&&ct.includes(plain(c.what[lang])),x.id+': science card (name, science, description)');
    assert(ct.includes(lang==='ru'?'Что меняет:':'What it changes:')&&ct.includes(plain(x.arms[x.default_arm].label[lang])+' → '),x.id+': what it changes, from the default arm');
    assert(card.includes('<code class="mute">'+x.id+'</code>'),x.id+': the code id only small and grey');
    if(!toggle&&x.status==='experimental')assert(strip(card).includes(x.save.where[lang].replace(/[<>'"]/g,' ').replace(/\s+/g,' ')),x.id+' says where it is changed');
  }
  for(const e of catalogue.methods){const c=data.cards.find(k=>(k.experiments||[]).includes(e.id));
    assert(c&&text.includes(strip(esc0(c.name[lang])))&&text.includes(strip(esc0(c.science[lang]))),'Experiment page: '+e.id+' shows its science card');}
  const pr=strip(html.slice(html.indexOf('data-xpm="parallel_recheck"'),html.indexOf('data-xpm="slider_fast"')));
  assert(lang==='ru'?/основн/.test(pr)&&!/перепроверять резерв/i.test(pr):/primary/.test(pr)&&!/re-check the reserve/i.test(pr),'parallel recheck re-checks the PRIMARY (pair_auto.py late_recheck)');
  assert(text.includes(lang==='ru'?'Симуляция предсказала':'Simulation predicted')&&text.includes(lang==='ru'?'На роутере измерили':'On the router we measured'));
  assert(text.includes('n=3')&&text.includes(lang==='ru'?'мин–макс':'min–max')&&text.includes('2026-11-07'),'router n, interval, date');
  assert(text.includes(lang==='ru'?'Вильсон 95 %':'Wilson 95 %'),'Wilson interval');
  assert(text.includes(lang==='ru'?'проверен: хуже':'tested: worse'),'state of the linked experiment from rpc experiment');
  assert(text.includes(lang==='ru'?'≈ 25 сут (593 ч)':'≈ 25 days (593 h)')&&text.includes(lang==='ru'?'по априорным частотам':'from prior rates'),'hours needed from rpc experiment');
  if(lang==='en'){const body=text.slice(text.indexOf('Experimental settings'));assert(!CYR.test(body),'English section has no Russian: '+(body.match(/.{20}[А-Яа-яЁё].{20}/)||[''])[0]);}
  const fm=html.slice(html.indexOf('data-xpm="failure_model"'));assert(/value="scientific" data-xp="failure_model" checked/.test(fm),'the router value is the checked arm');
}
{
  const m=await mounted('ru',{settings:{failure_model:'hmm-fast'}}),html=m.host.innerHTML;
  const fm=html.slice(html.indexOf('data-xpm="failure_model"'),html.indexOf('data-xpm="primary_stable"'));
  assert(!/checked/.test(fm)&&/другое значение: hmm-fast/.test(fm),'hmm-fast: no arm checked, the value named');
  const q=await mounted('ru',{noInventory:true});const qs=q.host.innerHTML.slice(q.host.innerHTML.indexOf('id="xs"'));assert(/RPC-INVENTORY-UNAVAILABLE/.test(qs)&&!/checked/.test(qs),'unread inventory: code shown, nothing checked');
  console.log('PASS: rendering RU/EN - every method, two arms, simulation vs router with n, date, intervals, agreement, linked experiment state and hours; rejected greyed');
}

// ---------- saving through the product's own RPCs ----------
{ // nothing changed
  const m=await mounted('ru');await m.XS.save();assert(m.toasts.some(x=>/Нечего сохранять/.test(x)));assert.equal(writes(m).length,0);
}
{ // the changed options only; Auto-off calls first; stored recovery fields; then read back
  const m=await mounted('ru'),X=m.XS;
  X.input(radio('probe_spread','ours'));X.input(radio('failure_model','ours'));X.input(radio('flap_model','scientific'));X.input(radio('heartbeat_quorum','scientific'));
  X.input(radio('server_pick_model','scientific'));X.input(radio('slider_fast','scientific'));X.input(radio('cusum_trigger','scientific'));X.input(radio('parallel_recheck','scientific'));
  X.input(radio('retry_backoff','scientific'));  // already the router value: no change
  assert.equal(X.changed().length,8);
  const before=m.calls.length;await X.save();await flush();
  const r=writes(m);
  assert.deepEqual(r.map(c=>c.method),['setup_recovery','setup_detector','setup_detector','setup_response','advisor_settings'],'Auto-off calls first');
  assert.deepEqual(r[0].params,['failures','successes','cooldown','min_dwell','return_policy','primary_successes','primary_stable','priority_member','failure_model','flap_model']);
  // a12-38: priority_member (stored value or 'primary') travels with the stored recovery rules
  assert.deepEqual(r[0].args,[3,2,60,60,'healthy_primary',2,120,'primary','consecutive','halflife']);
  assert.deepEqual([r[1].params,r[1].args],[['parallel_recheck'],[true]],'the detector stop option alone, before the others');
  assert.deepEqual([r[2].params,r[2].args],[['probe_spread','heartbeat_quorum','cusum_trigger'],[false,true,true]]);
  assert.deepEqual([r[3].params,r[3].args],[['metric','server_pick_model'],['icmp-8.8.8.8','bayes']]);
  assert.deepEqual([r[4].params,r[4].args],[['mode','window','fast'],['advice',7,true]]);
  assert(m.toasts.some(x=>/Сохранено/.test(x)),'confirmed');assert.equal(X.changed().length,0);
  assert(m.calls.slice(before).some(c=>c.method==='inventory'),'values read back from the router');
}
{ // Auto running: the router refuses the Auto-loop call, nothing else is sent, the page explains how to stop Auto
  const m=await mounted('ru',{answers:{setup_recovery:()=>({saved:false,code:'CONFIG-STOP-AUTO-FIRST'})}}),X=m.XS;
  X.input(radio('primary_stable','ours'));X.input(radio('heartbeat_quorum','scientific'));await X.save();await flush();
  assert.deepEqual(writes(m).map(c=>c.method),['setup_recovery'],'refused first call: nothing else written');
  const md=m.modals.find(x=>/Не сохранено/.test(x.title));
  assert(md&&/CONFIG-STOP-AUTO-FIRST/.test(md.body)&&/Ничего не записано/.test(md.body)&&/включать Auto обратно будете вы/.test(md.body),'explained: '+JSON.stringify(md));
  assert.equal(X.changed().length,2,'the choice stays for another try');assert.equal(X.state.busy,false,'lock released');
}
{ // another refusal: its code; a partial save is said
  const m=await mounted('ru',{answers:{setup_response:()=>({saved:false,code:'RESPONSE-METRIC-INVALID'})}}),X=m.XS;
  X.input(radio('rtt_watch','scientific'));X.input(radio('server_pick_model','scientific'));await X.save();await flush();
  const md=m.modals.find(x=>/RESPONSE-METRIC-INVALID/.test(x.body));assert(md&&/часть методов уже сохранена/.test(md.body));
}
{ // the choice back to the router value is no change; rejected / consent-only methods cannot be chosen; discard
  const m=await mounted('ru'),X=m.XS;
  X.input(radio('failure_model','ours'));X.input(radio('failure_model','scientific'));assert.equal(X.changed().length,0);
  X.input(radio('golden_phases','scientific'));X.input(radio('slider_turbo','scientific'));X.input(radio('flow_reset','ours'));assert.equal(X.changed().length,0);
  X.input(radio('advisor_mode','scientific'));assert.equal(X.changed().length,1);X.act('discard');assert.equal(X.changed().length,0);
}
{ // never: Auto start, terms, manual switch, experiment start, turbo consent
  const m=await mounted('ru'),X=m.XS;
  for(const x of data.methods)if(x.status==='experimental'&&x.save.rpc!=='none')X.input(radio(x.id,x.default_arm==='ours'?'scientific':'ours'));
  await X.save();await flush();
  const methods=writes(m).map(c=>c.method);
  assert(!methods.some(x=>/native_|auto_|terms|pair_|manual|experiment_/.test(x)),'no Auto start, terms, switch or experiment: '+methods);
  assert(!writes(m).some(c=>c.params.includes('turbo')||c.params.includes('turbo_ack')));
  { // inventory unread: no write is built from the built-in defaults; the controls are disabled
  const m=await mounted('ru',{noInventory:true}),X=m.XS;
  assert(/type="radio"[^>]*disabled/.test(m.host.innerHTML)&&/data-xa="save" disabled/.test(m.host.innerHTML),'radios and Save disabled while unread');
  X.input(radio('primary_stable','ours'));X.input(radio('server_pick_model','scientific'));
  assert.strictEqual(X.calls(X.changed()),null,'calls() refuses without the inventory');
  await X.save();await flush();assert.equal(writes(m).length,0,'nothing written over the stored rules');assert(m.toasts.some(x=>/не прочитаны/.test(x)));
}
{ // the inventory is read again right before the calls: a rule changed since mount is not overwritten with the stale value
  let n=0;const m=await mounted('ru',{answers:{inventory:()=>({settings:Object.assign({},SETTINGS,n++?{recovery_failures:5}:{}),profiles:[],servers:[]})}}),X=m.XS;
  X.input(radio('primary_stable','ours'));await X.save();await flush();
  const r=writes(m).find(c=>c.method==='setup_recovery');assert(r&&r.args[0]===5,'fresh failures=5 sent, not the mount-time 3: '+(r&&r.args));
}
{ // inventory lost on the re-read: nothing is written
  let n=0;const m=await mounted('ru',{answers:{inventory:()=>n++?{error:'RPC-INVENTORY-UNAVAILABLE'}:{settings:SETTINGS,profiles:[],servers:[]}}}),X=m.XS;
  X.input(radio('primary_stable','ours'));await X.save();await flush();assert.equal(writes(m).length,0);
}
{ // an experiment is active: Save is blocked with a warning
  const m=await mounted('ru',{answers:{experiment:()=>Object.assign(expReply(),{experiment:{status:'running'}})}}),X=m.XS;
  await flush();X.input(radio('primary_stable','ours'));await X.save();await flush();
  assert.equal(writes(m).length,0,'no write during an experiment');assert(m.toasts.some(x=>/Идёт эксперимент/.test(x)));
}
console.log('PASS: saving - only changed options, the product RPCs, Auto-off calls first, refusals explained (CONFIG-STOP-AUTO-FIRST writes nothing), never Auto/terms/turbo/experiment');
}
})().catch(e=>{console.error(e);process.exit(1);});
