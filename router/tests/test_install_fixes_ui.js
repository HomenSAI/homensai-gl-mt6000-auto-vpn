// Install run 1 (emulator, 07.11.2026), page part: G12 first-run state when the router service does not answer yet,
// G13 language from the browser, G4 the amber LUA-MODULE-MISSING line. Runs the SHIPPED page (approved_page.js).
'use strict';
const assert=require('assert');
const {load}=require('./approved_page');

function rootModel(){let html='';return {get html(){return html;},root:{className:'',set innerHTML(v){html=v;},get innerHTML(){return html;},setAttribute(){},removeAttribute(){},
  addEventListener(){},querySelector(){return null;},querySelectorAll(){return [];},contains(){return false;},appendChild(){}}};}

(async()=>{
// ---------- G13: browser language when nothing is chosen ----------
{
  assert.equal(load({navigator:{language:'en-US'}}).T.pickLocale({}),'en','an English browser gets English');
  assert.equal(load({navigator:{languages:['de-DE','ru']}}).T.pickLocale({}),'en','any non-Russian browser language gets English');
  for(const l of ['ru-RU','uk','be-BY','kk'])assert.equal(load({navigator:{language:l}}).T.pickLocale({}),'ru',l);
  assert.equal(load({}).T.pickLocale({}),'ru','no browser language: Russian stays the default');
  const {T,stored}=load({navigator:{language:'en-US'}});
  assert.equal(T.pickLocale({appearance_language:'ru'}),'ru','the router appearance wins over the browser');
  stored['homensai-vpn-language']='ru';assert.equal(T.pickLocale({appearance_language:'en'}),'ru','the stored choice wins');
}
console.log('PASS: G13 language: ?lang, stored choice, router appearance, then the browser (RU when unknown)');

// ---------- G12: the service does not answer yet -> clear first-run banner, then the wizard as soon as it answers ----------
{
  const {c,T,inventory}=load({scn:'first',navigator:{language:'en-US'}});
  const m=rootModel();
  c.HVX.boot(m.root,[{profiles:[],servers:[],settings:{},error:'RPC-INVENTORY-UNAVAILABLE'},{rpc_error:'RPC-UNAVAILABLE'}]);
  T.snap();let banner=T.B.banner();
  assert(banner.includes('data-first-run-wait'),'the first-run wait banner is shown');
  assert(banner.includes('The router service is not answering yet')&&banner.includes('data-h="install-guide"'),'English text with the Help → Install link');
  assert(!m.html.includes('class="wiz'),'no wizard before the router answers');
  assert.equal(c.pollFns.length,1,'one poll callback');
  await c.pollFns[0]();for(let i=0;i<5;i++)await new Promise(r=>setTimeout(r,10));
  assert(!T.HV.inv.error,'the settings were read on the retry');
  assert(m.html.includes('class="wiz'),'the wizard opens once the unconfigured router answers');
  T.snap();assert(!T.B.banner().includes('data-first-run-wait'),'the banner is gone');
  void inventory;
}
{
  // a configured router that answers late: the banner goes, no wizard over an existing setup
  const {c,T}=load({scn:'ok'});const m=rootModel();
  c.HVX.boot(m.root,[{profiles:[],servers:[],settings:{},error:'RPC-INVENTORY-UNAVAILABLE'},{rpc_error:'RPC-UNAVAILABLE'}]);
  T.snap();assert(T.B.banner().includes('data-first-run-wait'));
  await c.pollFns[0]();for(let i=0;i<5;i++)await new Promise(r=>setTimeout(r,10));
  T.snap();assert(!T.HV.inv.error&&!m.html.includes('class="wiz')&&!T.B.banner().includes('data-first-run-wait'),'configured: dashboard, no wizard, no banner');
}
console.log('PASS: G12 no answer yet: banner with Help → Install, retry every poll, wizard after the first answer of an unconfigured router');

// ---------- G4: LUA-MODULE-MISSING line with the package ----------
{
  const {T}=load({mutate:({status})=>{status.lua_dependency={code:'LUA-MODULE-MISSING',module:'uloop',package:'libubox-lua',time:1};}});
  T.snap();const html=T.B.banner();
  assert(/class="note warn warnbar" data-install-reason="LUA-MODULE-MISSING"/.test(html),'amber line');
  assert(html.includes('(opkg install libubox-lua)'),'names the package');
  const bad=load({mutate:({status})=>{status.lua_dependency={code:'LUA-MODULE-MISSING',package:'x; rm -rf /'};}}).T;bad.snap();
  assert(!bad.B.banner().includes('rm -rf'),'a strange package name is not shown');
}
console.log('PASS: G4 LUA-MODULE-MISSING: amber install-reason line with the opkg package');

// ---------- E-2 (install run 4): a slow router saves after LuCI's 20 s -> the page reads the settings until they show the save ----------
const PAIR={pairP:'wireguard:peer_2002',pairR:'openvpn:1_2020'};
function savedLater(inventory,after){let n=0;return ()=>{if(++n>after)Object.assign(inventory.settings,{onboarding_complete:true,onboarding_version:1,plan_source:PAIR.pairP,plan_target:PAIR.pairR});return inventory;};}
// the preview fixture answers setup_onboarding itself; these cases replace that answer (recorded like every call)
function wizardWith(answer,inventory){
  const p=load({scn:'first',lang:'en',answers:inventory?{inventory:()=>inventory()}:{}});
  const declare=p.c.rpc.declare;
  p.c.rpc.declare=spec=>spec.method!=='setup_onboarding'?declare(spec):(...args)=>{p.calls.push({method:spec.method,args});return Promise.resolve().then(answer);};
  p.T.HV.waitMs=1;p.T.HV.wiz=true;p.T.HV.step=4;Object.assign(p.T.draft(),PAIR);
  return p;
}
{
  // the router answers ONBOARDING-SAVE-PENDING (its save goes on in the background); the settings show it two reads later
  let later=null;const p=wizardWith(()=>({saved:false,pending:true,code:'ONBOARDING-SAVE-PENDING'}),()=>later());
  later=savedLater(p.inventory,2);
  assert.equal(await p.T.wizardSave(false),true,'confirmed by the settings');
  assert(p.toasts.includes('Saving… checking the router'),'the person sees that the save is being checked: '+JSON.stringify(p.toasts));
  assert.equal(p.modals.length,0,'no failure window');
  assert.deepEqual(p.methods(),['setup_onboarding'],'one save, never terms or Auto');
}
{
  // LuCI aborts the call (lost answer): the same reconcile; the save shows up in the settings
  let later=null;const p=wizardWith(()=>{throw new Error('XHR request timed out');},()=>later());
  later=savedLater(p.inventory,1);
  assert.equal(await p.T.wizardSave(false),true,'a lost answer is not a failure when the router saved');
  assert.equal(p.modals.length,0);
}
{
  // nothing is saved within the checks: ONBOARDING-SAVE-UNCONFIRMED, the draft stays for a repeat
  const p=wizardWith(()=>{throw new Error('XHR request timed out');});
  assert.equal(await p.T.wizardSave(false),false);
  assert.equal(p.modals.length,1);assert(p.modals[0].body.includes('ONBOARDING-SAVE-UNCONFIRMED'),'the failure names the code');
  assert.equal(p.calls.filter(x=>x.method==='inventory').length,36,'36 reads, 5 s apart on the router = 3 minutes');
  assert.equal(p.T.draft().pairP,PAIR.pairP,'the draft is kept');
}
{
  // a refusal with a code is still shown at once (no 3-minute wait for a real refusal)
  const p=wizardWith(()=>({saved:false,code:'TELEGRAM-TOKEN-REQUIRED'}));
  assert.equal(await p.T.wizardSave(false),false);
  assert(p.modals[0].body.includes('TELEGRAM-TOKEN-REQUIRED'));
  assert.equal(p.calls.filter(x=>x.method==='inventory').length,0);
}
console.log('PASS: E-2 save without starting: pending or lost answer -> settings re-read until they show the save; otherwise ONBOARDING-SAVE-UNCONFIRMED');

// ---------- E-8 + E-4 (install run 3): step 2 without clients; a router without GL.iNet firmware is not named as a GL model ----------
{
  const p=load({scn:'first',lang:'en'});
  p.profiles.length=0;p.inventory.profiles.length=0;p.T.HV.wiz=true;p.T.HV.step=2;p.T.snap();
  const w=p.T.wizard();
  assert(w.includes('No VPN clients found.'),'says that nothing was found');
  assert(!w.includes('were found'),'never claims that clients were found');
}
{
  const p=load({scn:'first',lang:'en',mutate:({status,settings})=>{settings.detected_router_model='unknown';status.system_readiness=Object.assign({},status.system_readiness,{board:{model:'QEMU',board_name:'linux,dummy-virt',firmware:'unknown',openwrt:'21.02.7'}});}});
  p.T.snap();const v=p.T.VER();
  assert.equal(v.gl,false);assert.equal(v.model,'OpenWrt · linux,dummy-virt');
  assert(!p.T.footerHTML().includes('GL-MT6000'),'no GL model names in the footer');
  const r=p.T.readinessHTML();
  assert(r.includes('PLAIN-OPENWRT-NOT-SUPPORTED')&&!r.includes('GL.iNet firmware unknown')&&!r.includes('GL-MT6000 has not yet'),'readiness: not supported, no GL wording');
  p.T.HV.wiz=true;p.T.HV.step=2;assert(!p.T.wizard().includes('GL.iNet → VPN'),'no link to a GL.iNet panel that does not exist');
}
{
  const p=load({scn:'ok',lang:'en'});p.T.snap();
  assert.equal(p.T.VER().gl,true,'GL routers keep their model text');
}
console.log('PASS: E-8 step 2 says "No VPN clients found."; E-4 plain OpenWrt: board name, PLAIN-OPENWRT-NOT-SUPPORTED, no GL wording');
})().catch(e=>{console.error(e);process.exit(1);});
