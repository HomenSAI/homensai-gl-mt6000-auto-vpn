// O8 (settings audit 16.11.2026, owner decision): a settings card is saved by ONE router call - all or nothing (one uci commit,
// S-01 flush). Before, «Нагрузка», «История», «Обнаружение», «Правила» (with «разрешить обрыв») and the expert detector sent two
// calls one after another: a power cut between them left the card half new, half old. The shipped page is driven in a vm.
'use strict';
const assert=require('assert');
const {load}=require('./approved_page');
const flush=()=>new Promise(r=>setTimeout(r,25));
const WRITES=/^(setup_(probe|response|stats|monitor|recovery|detector|system|lanes|batch))$/;
const writes=p=>p.calls.filter(c=>WRITES.test(c.method));
const same=(a,b,m)=>assert.equal(JSON.stringify(a),JSON.stringify(b),m);
function batch(p,label){
  const w=writes(p);
  assert.equal(w.length,1,label+': one write call, got '+w.map(c=>c.method).join(','));
  assert.equal(w[0].method,'setup_batch',label+': the card goes as setup_batch');
  same(w[0].params,['parts'],label+': one field parts');
  const parts=w[0].args[0];
  assert(Array.isArray(parts)&&parts.length>=2,label+': at least two parts');
  parts.forEach(x=>assert(x&&typeof x.method==='string'&&x.args&&typeof x.args==='object',label+': {method,args} parts'));
  return parts;
}

(async()=>{
{ // «Нагрузка»: level + metric
  const p=load({scn:'off'});const d=p.T.draft();d.level=4;d.method='websites';d.pingInt=120;
  await p.T.saveSection('load');await flush();
  const parts=batch(p,'load');
  same(parts.map(x=>x.method),['setup_probe','setup_response']);
  assert.equal(parts[0].args.level,4);assert.equal(typeof parts[0].args.boost,'boolean');
  assert.equal(parts[1].args.metric,'websites');assert.equal(parts[1].args.ping_interval,120);
}
console.log('PASS: «Нагрузка» is one setup_batch call (setup_probe + setup_response)');
{ // «История»: stats mode + live log/history days
  const p=load({scn:'off'});const d=p.T.draft();d.mode='diagnostic';d.diagHours=24;d.live=500;d.days=3;
  await p.T.saveSection('history');await flush();
  const parts=batch(p,'history');
  same(parts.map(x=>x.method),['setup_stats','setup_monitor']);
  same(parts[0].args,{mode:'diagnostic',hours:24});
  assert.equal(parts[1].args.live_log_limit,500);assert.equal(parts[1].args.history_days,3);
}
console.log('PASS: «История» is one setup_batch call (setup_stats + setup_monitor)');
{ // «Обнаружение»: failure model + pick model
  const p=load({scn:'off'});const d=p.T.draft();d.failModel=d.failModel==='consecutive'?'hmm':'consecutive';d.pickModel=d.pickModel==='bayes'?'simple':'bayes';const want=[d.failModel,d.pickModel];
  await p.T.saveSection('detect');await flush();
  const parts=batch(p,'detect');
  same(parts.map(x=>x.method),['setup_recovery','setup_response']);
  assert.equal(parts[0].args.failure_model,want[0]);assert.equal(parts[1].args.server_pick_model,want[1]);
}
console.log('PASS: «Обнаружение» is one setup_batch call (setup_recovery + setup_response)');
{ // «Правила» with «разрешить обрыв» changed: rules + pair in one transaction, the pair part carries the card's interval
  const p=load({scn:'off'});const d=p.T.draft();d.allowDrop=!(p.T.HV.inv.settings.native_session_loss===true);const drop=d.allowDrop;
  const stored=Number(p.T.HV.inv.settings.interval)||10;
  await p.T.saveSection('rules');await flush();
  const parts=batch(p,'rules');
  same(parts.map(x=>x.method),['setup_recovery','setup_system']);
  assert.equal(parts[1].args.session_loss,drop);
  assert.equal(parts[1].args.interval,stored,'the pair part keeps the stored interval');
  assert(!('interval' in parts[0].args),'O4: the rules card does not write the interval');
}
console.log('PASS: «Правила» + «разрешить обрыв» is one setup_batch call (setup_recovery + setup_system)');
{ // «Правила» alone stays the single old call
  const p=load({scn:'off'});const d=p.T.draft();d.fails=4;
  await p.T.saveSection('rules');await flush();
  const w=writes(p);same(w.map(c=>c.method),['setup_recovery']);
}
console.log('PASS: a card with one part keeps its single call');
{ // the wizard: a changed probe level goes inside setup_onboarding, no second call afterwards
  const p=load({scn:'off'});
  p.T.HV.waitMs=1;const d=p.T.draft();d.pairP=d.pairP||(p.profiles[0]&&p.profiles[0].id);d.pairR=d.pairR||(p.profiles[1]&&p.profiles[1].id);
  d.level=Number(((p.T.HV.st||{}).probe_policy||{}).level)===5?4:5;
  await p.T.wizardSave(false);await flush();
  const w=p.calls.filter(c=>/^setup_(onboarding|probe)$/.test(c.method));
  same(w.map(c=>c.method),['setup_onboarding'],'one wizard call');
  assert(w[0].params.indexOf('probe')>=0,'the level travels in the wizard transaction');
}
console.log('PASS: the wizard sends its probe level in setup_onboarding (one transaction)');
{ // O4: the interval has one owner - the rules and monitor cards show it, the monitor card sends the stored value
  const p=load({scn:'off'});const d=p.T.draft();d.checkpoint=600;d.monInterval=77;d.interval=77;
  const stored=Number(p.T.HV.inv.settings.interval)||10;
  await p.T.saveSection('monitor');await flush();
  const m=p.calls.filter(c=>c.method==='setup_monitor');
  assert.equal(m.length,1);assert.equal(m[0].args[m[0].params.indexOf('interval')],stored,'the monitor card never writes its own interval');
  const src=require('./approved_page').pageSource();
  assert(!/fNum\('(interval|monInterval)'/.test(src),'no interval input outside the load card');
  assert(!/'rescue_stable','interval'/.test(src),'no setup_recovery call of the page sends the interval');
}
console.log('PASS: O4 - the check interval is changed only in the «Нагрузка» card');
{ // O7: a stored probe limit 17..32 is kept, not lowered to 16
  const p=load({scn:'off',mutate:x=>{x.settings.probe_limit=24;}});const d=p.T.draft();d.days=3;d.live=500;d.mode='work';
  await p.T.saveSection('history');await flush();
  const parts=batch(p,'history');assert.equal(parts[1].args.probe_limit,24,'kept as it is');
  assert.equal(p.T.draft().probeLimit,24,'the draft shows the stored value');
}
console.log('PASS: O7 - a stored probe limit above 16 is kept');
{ // O2: switching the page language also sets the language of the Telegram reports
  const p=load({scn:'off',mutate:x=>{x.settings.appearance_language='ru';}});
  p.T.setLocale('ru');
  p.T.HV.root={contains:()=>true,innerHTML:'',querySelector:()=>null,querySelectorAll:()=>[]};
  const click=()=>{try{p.T.onClick({target:{closest:()=>({dataset:{act:'lang'},closest:()=>null,getAttribute:()=>null})},preventDefault(){}});}catch(e){/* render without a DOM */}};
  click();await flush();
  const c=p.calls.filter(x=>x.method==='setup_appearance');
  assert.equal(c.length,1,'one setup_appearance call');same(c[0].args,['en']);
  p.settings.appearance_language='en';click();await flush();
  same(p.calls.filter(x=>x.method==='setup_appearance').map(x=>x.args[0]),['en','ru']);
}
console.log('PASS: O2 - the page language is written for the Telegram reports');
{ // critic B4 T-4: opening the page never rewrites a SAVED router language (only the owner's switch does); an unsaved one is saved once
  const views=require('fs').readFileSync(require('path').join(require('./approved_page').ROOT,'router/ui/views.js'),'utf8');
  assert(/appearance_language!=='ru'&&HV\.inv\.settings\.appearance_language!=='en'\)appearanceLanguage\(locale\)/.test(views),'T-4: on open only when nothing is saved');
  assert(!/appearance_language!==locale\)appearanceLanguage/.test(views),'T-4: no write on every open');
}
console.log('PASS: T-4 - the page language is written on open only when the router has none');
})().catch(e=>{console.error(e);process.exit(1);});
