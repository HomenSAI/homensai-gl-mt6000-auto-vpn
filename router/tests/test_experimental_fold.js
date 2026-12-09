// «Экспериментальные настройки» / "Experimental settings", a12-82 (owner 26.11.2026): only the methods the product uses stay open;
// every other one goes into ONE collapsed block (<details data-xs-fold>, closed on every page load) at the bottom of the section.
// The split comes from the data (experiment_methods.json -> experimental_settings.methods[].shown = "used" | "folded"), never from
// an id list in the page code; a method inside the block keeps its controls and saves exactly as before. Runs on the SHIPPED
// module exp<N>.js (built by router/build_sidebar_ui.py), RU and EN.
'use strict';
const fs=require('fs'),path=require('path'),vm=require('vm'),assert=require('assert');
const {ROOT,app}=require('./approved_page');
const number=app.ui_module.replace(/^dashboard/,'');
const moduleText=fs.readFileSync(path.join(ROOT,'router/files/www/luci-static/resources/homensai-vpn/exp'+number+'.js'),'utf8');
const catalogue=JSON.parse(fs.readFileSync(path.join(ROOT,'router/files/usr/lib/homensai-vpn/experiment_methods.json'),'utf8'));
const data=catalogue.experimental_settings;
const SETTINGS={failure_model:'hmm',recovery_failures:3,recovery_successes:2,recovery_cooldown:60,recovery_min_dwell:60,recovery_return_policy:'hold_reserve',
  recovery_primary_successes:2,recovery_primary_stable:120,recovery_rescue_stable:10,recovery_flap_model:'double',retry_backoff:'fibonacci',probe_spread:true,
  reserve_probe_interval:0,heartbeat_quorum:false,parallel_recheck:false,slider_fast:false,slider_turbo:false,advisor_mode:'advice',advisor_window:7,
  cusum_trigger:false,rtt_watch:false,server_pick_model:'simple',response_metric:'icmp-8.8.8.8'};
function expReply(){return {v:1,now:1800000000,catalogue:{methods:catalogue.methods.map(m=>Object.assign({},m,{needed:{hours:593,source:'prior'}})),
  metrics:catalogue.metrics,alpha:0.05,power:0.8,baseline:{source:'prior'},curve:[],curve_about:'',durations:[3600],reports:[3600],telegram:[0]},experiment:null,report:null,live:null,runner:false,blockers:{shadow:[],live:[]}};}
// text: the module (optionally with other XS_DATA, to prove the split follows the data)
function make(lang,text){
  const calls=[],toasts=[],modals=[];
  const t=(ru,en)=>lang==='en'?(en===undefined?ru:en):ru;
  const esc=s=>String(s==null?'':s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const answers={experiment:()=>expReply(),inventory:()=>({settings:Object.assign({},SETTINGS),profiles:[],servers:[]}),
    setup_recovery:()=>({saved:true}),setup_detector:()=>({saved:true}),setup_response:()=>({saved:true}),advisor_settings:()=>({saved:true,code:null})};
  const ctx={t,esc,toast:m=>toasts.push(m),modal:o=>{modals.push(o);return {};},
    rpcCall:(method,params)=>(...args)=>{calls.push({method,params,args});const a=answers[method];return Promise.resolve(a?a(args):{});}};
  const sandbox={console,Date,Math,JSON,Promise,Object,Array,Number,String,Boolean,isFinite,setInterval:()=>1,clearInterval(){},document:{hidden:false}};
  vm.createContext(sandbox);sandbox.baseclass={extend:o=>o};
  const api=vm.runInContext('(function(){'+(text||moduleText).replace(/^\/\/.*\n/,'')+'})()',sandbox).create(ctx);
  const host={innerHTML:'',isConnected:true,listeners:{},addEventListener(k,f){(this.listeners[k]=this.listeners[k]||[]).push(f);},querySelector(){return null;},querySelectorAll(){return [];},contains(){return true;}};
  return {api,XS:api._test.XS,host,calls,toasts,modals};
}
const flush=()=>new Promise(r=>setTimeout(r,15));
async function mounted(lang,text){const m=make(lang,text);m.api.mount(m.host);await flush();return m;}
const FOLD='<details class="xsf" data-xs-fold';
// the collapsed block of the section: [start, end) in the html, its opening tag and its summary text
function block(html){
  const s=html.indexOf(FOLD);assert(s>0,'the section has the collapsed block');
  assert.equal(html.indexOf(FOLD,s+1),-1,'exactly ONE collapsed block');
  const e=html.indexOf('</details>',s);  // the cards inside carry no <details> of their own
  assert(!html.slice(s+FOLD.length,e).includes('<details'),'no nested details inside the block');
  const tag=html.slice(s,html.indexOf('>',s)+1),sum=html.slice(html.indexOf('<summary>',s)+9,html.indexOf('</summary>',s));
  return {s,e,tag,sum};
}
const at=(html,id)=>{const i=html.indexOf('data-xpm="'+id+'"');assert(i>0,id+' is rendered');return i;};
const cardOf=(html,id)=>{const i=at(html,id),j=html.indexOf('data-xpm="',i+12);return html.slice(i,j>0?j:html.length);};
const radio=(id,arm)=>({dataset:{xp:id},value:arm});
const writes=m=>m.calls.filter(c=>/^(setup_|advisor_)/.test(c.method));

(async()=>{
const used=data.methods.filter(m=>m.shown==='used'&&m.status!=='rejected'),folded=data.methods.filter(m=>!(m.shown==='used'&&m.status!=='rejected'));
assert(used.length>0&&folded.length>0,'the data has both groups');
assert(data.methods.every(m=>m.shown==='used'||m.shown==='folded'),'every method says where it is shown');

for(const lang of ['ru','en']){
  const m=await mounted(lang),html=m.host.innerHTML,b=block(html),end=html.indexOf('data-xa="save"');
  // (a) used methods open, before the block
  for(const x of used)assert(at(html,x.id)<b.s,lang+': '+x.id+' (used) is outside the collapsed block');
  // (b) every other method inside the block
  for(const x of folded){const i=at(html,x.id);assert(i>b.s&&i<b.e,lang+': '+x.id+' ('+x.shown+'/'+x.status+') is inside the collapsed block');}
  assert(b.e<end,'the block sits at the bottom of the section, before its save bar');
  // (c) closed by default
  assert(!/\sopen[\s>]/.test(b.tag),lang+': the block is closed by default: '+b.tag);
  // (e) the count in the summary
  assert.equal(b.sum,lang==='ru'?'Остальные экспериментальные настройки ('+folded.length+') — не используются':'Other experimental settings ('+folded.length+') — not in use',lang+' summary');
  if(lang==='en')assert(!/[А-Яа-яЁё]/.test(html.slice(b.s,b.e)),'English block has no Russian');
  // (d) a method inside renders its controls
  const inside=folded.filter(x=>x.status==='experimental'&&x.save.rpc!=='none');
  assert(inside.length>0,'a saveable method is folded');
  for(const x of inside)assert.equal((cardOf(html,x.id).match(/type="radio"/g)||[]).length,2,lang+': '+x.id+' keeps its two-way choice inside the block');
  console.log('PASS '+lang+': '+used.length+' used open ('+used.map(x=>x.id).join(', ')+'), '+folded.length+' in one closed block, summary «'+b.sum+'»');
}

{ // (d) a method inside the block saves exactly as before (parallel_recheck: setup_detector, an Auto-off option alone)
  const x=folded.find(k=>k.id==='parallel_recheck')||folded.find(k=>k.status==='experimental'&&k.save.rpc!=='none');
  const m=await mounted('ru'),arm=x.default_arm==='ours'?'scientific':'ours';
  m.XS.input(radio(x.id,arm));assert.equal(m.XS.changed().length,1,'the folded choice counts as a change');
  await m.XS.save();await flush();
  const w=writes(m);assert.equal(w.length,1,'one write: '+JSON.stringify(w));
  assert.equal(w[0].method,x.save.rpc);
  const v=x.arms[arm].value;for(const k of Object.keys(v)){const p=k==='failure_model'?k:k.replace(/^recovery_/,'');assert(w[0].params.includes(p)||w[0].params.includes(k),k+' sent');}
  assert(m.toasts.some(s=>/Сохранено/.test(s)),'confirmed by the router');
  console.log('PASS: '+x.id+' inside the block saves through '+x.save.rpc+' '+JSON.stringify(w[0].params)+' = '+JSON.stringify(w[0].args));
}

{ // the open state survives a repaint of this page view, never a new page load
  const m=await mounted('ru');
  for(const f of m.host.listeners.toggle||[])f({target:{hasAttribute:k=>k==='data-xs-fold',open:true}});
  m.XS.act('discard');  // repaints the page
  assert(/\sopen[\s>]/.test(block(m.host.innerHTML).tag),'opened by the viewer: stays open across a repaint');
  const fresh=await mounted('ru');
  assert(!/\sopen[\s>]/.test(block(fresh.host.innerHTML).tag),'a new page load: closed again');
  console.log('PASS: open state kept across repaints only; a new page load starts closed');
}

{ // the split follows the DATA: flip one used and one folded method in XS_DATA, the page follows without a code change
  const d=JSON.parse(JSON.stringify(data)),a=used[0].id,f=folded.find(x=>x.status!=='rejected').id;
  d.methods.forEach(x=>{if(x.id===a)x.shown='folded';else if(x.id===f)x.shown='used';});
  const text=moduleText.replace(/var XS_DATA=.*;$/m,()=>'var XS_DATA='+JSON.stringify(d)+';');
  assert.notEqual(text,moduleText);
  const m=await mounted('en',text),html=m.host.innerHTML,b=block(html);
  assert(at(html,a)>b.s&&at(html,a)<b.e,a+' folded by the data');assert(at(html,f)<b.s,f+' opened by the data');
  assert.equal(b.sum,'Other experimental settings ('+folded.length+') — not in use','the count still follows the data');
  // every method used -> no block at all
  d.methods.forEach(x=>{x.shown=x.status==='rejected'?'folded':'used';});d.methods=d.methods.filter(x=>x.status!=='rejected');
  const all=await mounted('ru',moduleText.replace(/var XS_DATA=.*;$/m,()=>'var XS_DATA='+JSON.stringify(d)+';'));
  assert(!all.host.innerHTML.includes(FOLD),'nothing to fold: no empty block');
  console.log('PASS: the split is read from experiment_methods.json (shown), not from the page code');
}
})().catch(e=>{console.error(e);process.exit(1);});
