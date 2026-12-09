// alpha12 lamp fixes (night 07-08.11.2026, private night run LAMPS-ANALYSIS; owner decision 08.11.2026).
// 1. PAIR-READINESS-CHANGED (a running session re-checks readiness right before a switch; HELD for 2-4 s, then RUNNING) is a
//    transient wait: the Auto lamp is never red "recovery needed" for it; after AUTO_TRANSIENT_GRACE (180 s) it turns grey stale
//    and the code stays in the line.
// 2. Owner Stop (requested=off, pair_phase=STOPPED, controller STOPPED): the Auto lamp says "Auto is off" even while the router
//    reports a readiness blocker for the next Start (RESERVE-NOT-CONNECTED, VENDOR-SETTLING); the code stays visible in the line.
//    A recovery code after Stop stays a real error.
// 3. Owner rule: main lamp GREEN = Auto works on a channel, YELLOW = transition, RED = internet proven down, GREY = Auto does not
//    work, told apart by words/icon: "Auto is off" (○, with the carrying channel) vs "No fresh data" (?). Red wins while stopped.
// 4. Owner rule 07.11.2026 (alpha12, second part): Auto requested ON but stuck (HELD / BLOCKED / STOPPED-ON-RESERVE / recovery with a
//    code that does not clear by itself, or a wait beyond 180 s) while the internet works = main GREY with a warning (⚠, "Auto is not
//    working: <reason>, internet via <channel>" + the code), never green. Short waits (< 180 s) are not grey. Red wins on a proven
//    outage; stale data stays "No fresh data" (?). Stop on the reserve stays "Auto is off"; Auto ON with a stopped controller is not.
// The shipped page runs in a vm (approved_page.js); RU and EN are both checked.
'use strict';
const assert=require('assert');
const {load}=require('./approved_page');

const bad=r=>{r.code='VPN-003';r.https_success=0;r.dns_ok=false;if(r.ping)r.ping.state='fail';};
const down=r=>{r.code='VPN-001';r.https_success=0;r.dns_ok=false;if(r.ping)r.ping.state='fail';};
const readiness=({status})=>{
  const ac=status.auto_control,n=status.native_failover,cp=status.channel_path;
  ac.pair_phase='HELD';ac.failure={code:'PAIR-READINESS-CHANGED',time:status.time};
  n.state='BLOCKED';n.blockers=['PAIR-READINESS-CHANGED'];n.readiness_verified=undefined;n.certified=undefined;
  cp.active_profile_id=null;cp.kernel_policy_verified=false;cp.confirmed=false;
};
const stopBlocker=code=>({status})=>{status.native_failover.blockers=[code];};
const failures=[];let passed=0;
function test(name,fn){
  for(const lang of ['ru','en'])try{fn(lang,lang==='ru');passed++;console.log('PASS: '+name+' ('+lang+')');}
  catch(err){failures.push(name+' '+lang);console.log('FAIL: '+name+' ('+lang+') :: '+String(err&&err.message||err).split(/\r?\n/)[0].slice(0,400));}
}
function view(opts){const p=load(opts);p.T.snap();return {p,o:p.T.overall(),ai:p.T.autoIndicator(),light:p.T.snap().light,detail:p.T.autoDetail()};}
// a fake clock: the router keeps reporting the same evidence (every observation stays fresh) while the page clock moves
function clocked(opts){
  const p=load(opts),base=Date.now()/1000;let clock=base;
  p.c.performance.now=()=>clock*1000;
  return {p,at(sec){clock=base+sec;const now=p.T.snap().now,last=p.status.time;
    const walk=x=>{if(!x||typeof x!=='object')return;for(const k of Object.keys(x)){if(['time','updated','checked_at','server_time'].includes(k)&&Number.isFinite(x[k]))x[k]+=now-last;else walk(x[k]);}};
    walk(p.status);p.T.snap();return {o:p.T.overall(),ai:p.T.autoIndicator(),light:p.T.snap().light,detail:p.T.autoDetail()};}};
}

// ---- 1. PAIR-READINESS-CHANGED is transient ----
test('PAIR-READINESS-CHANGED is in AUTO_TRANSIENT',()=>{
  const src=require('./approved_page').pageSource();
  assert(/var AUTO_TRANSIENT=\[[^\]]*'PAIR-READINESS-CHANGED'/.test(src),'the shipped page lists the code as transient');
});
test('fresh HELD + BLOCKED PAIR-READINESS-CHANGED, no active route: Auto lamp not red, not stuck',(lang,ru)=>{
  const {o,ai,light}=view({lang,scn:'ok',mutate:readiness});
  assert.notEqual(ai.lamp,'r','Auto lamp '+ai.lamp+' '+ai.text);
  assert.notEqual(ai.key,'stuck','Auto key '+ai.key+' '+ai.text);
  assert.equal(light.key,'unknown','the Auto light model waits ("Updating data"): '+light.key+' '+light.title);
  assert((ru?/^Обновление данных$/:/^Updating data$/).test(light.title),'words: '+light.title);
  assert.equal(light.code,'PAIR-READINESS-CHANGED','the code stays on the light');
  assert(!light.stale,'not stale at first sight');
  assert.notEqual(o.lamp,'r','the main lamp is not red during the re-check: '+o.title);
});
test('PAIR-READINESS-CHANGED still there after 180 s: grey "Auto is not working" (⚠), the code in the line',(lang,ru)=>{
  const c=clocked({lang,scn:'ok',mutate:readiness});
  let v=c.at(0);assert.notEqual(v.ai.lamp,'r','t=0 '+v.ai.text);
  v=c.at(170);assert.notEqual(v.ai.key,'stuck-wait','t=170: still waiting, not stuck: '+v.ai.text);assert.notEqual(v.ai.lamp,'r','t=170 '+v.ai.text);
  assert.notEqual(v.o.lamp,'n','t=170: a short wait is never grey: '+v.o.title);
  v=c.at(185);
  assert.equal(v.ai.lamp,'n','t=185: grey: '+v.ai.lamp+' '+v.ai.text);
  assert.equal(v.ai.key,'stuck-wait','t=185: the stuck wait is "Auto is not working", not "no fresh data": '+v.ai.key);
  assert.equal(v.ai.icon,'⚠');assert((ru?/^Auto не работает/:/^Auto not working/).test(v.ai.text),'Auto words: '+v.ai.text);
  assert(v.detail.indexOf('PAIR-READINESS-CHANGED')>=0,'t=185: the line names the code: '+v.detail);
  assert.notEqual(v.o.lamp,'r','t=185: the main lamp is not red (internet not proven down): '+v.o.title);
  assert.equal(v.o.lamp,'n','t=185: main grey: '+v.o.title);assert.equal(v.o.key,'auto-stuck');assert.equal(v.o.icon,'⚠');
});
test('the re-check clears: RUNNING again on the reserve is green',(lang)=>{
  const c=clocked({lang,scn:'ok',mutate:readiness});c.at(0);
  const st=c.p.status;Object.assign(st.auto_control,{pair_phase:'RUNNING',failure:null});Object.assign(st.native_failover,{state:'OBSERVING',blockers:[],readiness_verified:true,certified:true});
  Object.assign(st.channel_path,{active_profile_id:st.native_failover.source,kernel_policy_verified:true,confirmed:true});
  const v=c.at(4);
  assert.equal(v.ai.lamp,'g','Auto on again: '+v.ai.text);assert.equal(v.o.lamp,'g','internet works: '+v.o.title);
});
test('a non-transient blocker in a running session is still red "recovery needed"',()=>{
  const {ai}=view({scn:'ok',mutate:({status})=>{readiness({status});status.native_failover.blockers=['PAIR-RECOVERY-REQUIRED'];}});
  assert.equal(ai.key,'stuck','real failure stays visible: '+ai.key+' '+ai.text);assert.equal(ai.lamp,'r');
});

// ---- 2. owner Stop: Auto lamp "Auto is off" regardless of readiness blockers ----
const OFF_WORDS=ru=>ru?/Auto выключен/:/Auto is off/;
for(const code of ['RESERVE-NOT-CONNECTED','VENDOR-SETTLING','SOURCE-NOT-VERIFIED'])test('Stop + blocker '+code+': Auto lamp says Auto is off, the code stays in the line',(lang,ru)=>{
  const {ai,light,detail}=view({lang,scn:'off',mutate:stopBlocker(code)});
  assert.equal(light.key,'off','light '+light.key+' '+light.title);
  assert.equal(ai.key,'off','Auto indicator '+ai.key+' '+ai.text);
  assert(OFF_WORDS(ru).test(ai.text),'Auto words: '+ai.text);
  assert.notEqual(ai.key,'stuck');
  if(code!=='VENDOR-SETTLING')assert(detail.indexOf(code)>=0,'the line keeps the code: '+detail);
});
test('Stop + recovery code: the Auto lamp keeps the real error',()=>{
  const {ai}=view({scn:'off',mutate:stopBlocker('PAIR-RECOVERY-REQUIRED')});
  assert.equal(ai.key,'stuck','recovery after Stop is still an error: '+ai.key+' '+ai.text);
});
test('Stop with every pair tunnel down (Kill Switch): Auto lamp says Auto is off, the main lamp is red',(lang,ru)=>{
  const {o,ai,detail}=view({lang,scn:'off',mutate:({status})=>{status.profiles.forEach(down);status.channel_path.active_profile_id=null;status.channel_path.kernel_policy_verified=false;}});
  assert.equal(ai.key,'off','Auto indicator '+ai.key+' '+ai.text);assert(OFF_WORDS(ru).test(ai.text),'Auto words: '+ai.text);
  assert(detail.indexOf('TUNNEL-DISCONNECTED')>=0,'the line names the Kill Switch state: '+detail);
  assert.equal(o.lamp,'r','no internet is proven: '+o.lamp+' '+o.title);assert.equal(o.icon,'✕');
});

// ---- 3. main lamp while Auto is off ----
test('Stop, internet through the primary: main GREY "Auto is off" with the channel',(lang,ru)=>{
  const {o,ai}=view({lang,scn:'off'});
  assert.equal(o.lamp,'n','main '+o.lamp+' '+o.title);assert.equal(o.key,'auto-off');assert.equal(o.icon,'○');
  assert((ru?/^Auto выключен, интернет через основной канал$/:/^Auto is off, internet via the primary$/).test(o.title),'title: '+o.title);
  assert(/WG · Amsterdam/.test(o.sub),'the line names the carrying channel: '+o.sub);
  assert(OFF_WORDS(ru).test(ai.text)&&ai.key==='off','Auto words: '+ai.text);
});
test('Stop + RESERVE-NOT-CONNECTED (night ownss): main grey Auto is off, not yellow "Checking the channel"',(lang,ru)=>{
  const {o}=view({lang,scn:'off',mutate:stopBlocker('RESERVE-NOT-CONNECTED')});
  assert.equal(o.lamp,'n','main '+o.lamp+' '+o.title);assert(OFF_WORDS(ru).test(o.title),'title: '+o.title);
});
test('Stop on the reserve: main grey, "via the reserve"',(lang,ru)=>{
  const {o}=view({lang,scn:'off',mutate:({status})=>{status.channel_path.active_profile_id=status.native_failover.target;}});
  assert.equal(o.lamp,'n');assert((ru?/^Auto выключен, интернет через резерв$/:/^Auto is off, internet via the reserve$/).test(o.title),'title: '+o.title);
});
test('Stop, carrying channel not reported: main grey "Auto is off" without a channel',(lang,ru)=>{
  const {o}=view({lang,scn:'off',mutate:({status})=>{status.channel_path.active_profile_id=null;status.channel_path.kernel_policy_verified=false;}});
  assert.equal(o.lamp,'n','main '+o.lamp+' '+o.title);assert((ru?/^Auto выключен$/:/^Auto is off$/).test(o.title),'title: '+o.title);assert.equal(o.icon,'○');
});
test('Stop, carrying channel being checked: grey Auto is off, not yellow',(lang,ru)=>{
  const {o}=view({lang,scn:'off',mutate:({status})=>{status.profiles[0].code='CHECK-001';}});
  assert.equal(o.lamp,'n','main '+o.lamp+' '+o.title);assert(OFF_WORDS(ru).test(o.title),'title: '+o.title);
});
test('Stop with stale data: grey "No fresh data" (?), not "Auto is off"',(lang,ru)=>{
  const {o}=view({lang,scn:'off',mutate:({status})=>{const old=400;status.time-=old;status.native_failover.time-=old;status.profiles.forEach(p=>{p.time-=old;if(p.ping)p.ping.time-=old;});}});
  assert.equal(o.lamp,'n');assert.equal(o.icon,'?','the stale grey has its own icon: '+o.title);assert((ru?/Нет свежих данных/:/No fresh data/).test(o.title),'title: '+o.title);
});
test('proven outage while stopped: carrying channel failed -> red',(lang)=>{
  const {o}=view({lang,scn:'off',mutate:({status})=>{bad(status.profiles[0]);}});
  assert.equal(o.lamp,'r','main '+o.lamp+' '+o.title);assert.equal(o.icon,'✕');
});
test('proven outage while stopped: both channels failed -> red',(lang)=>{
  const {o}=view({lang,scn:'off',mutate:({status})=>{status.profiles.forEach(bad);}});
  assert.equal(o.lamp,'r','main '+o.lamp+' '+o.title);
});
test('proven outage while stopped: both channels failed, no route reported -> red',(lang,ru)=>{
  const {o}=view({lang,scn:'off',mutate:({status})=>{status.profiles.forEach(bad);status.channel_path.active_profile_id=null;status.channel_path.kernel_policy_verified=false;}});
  assert.equal(o.lamp,'r','main '+o.lamp+' '+o.title);assert((ru?/^Нет интернета через VPN$/:/^No internet through the VPN$/).test(o.title),'title: '+o.title);
});
test('proven outage while stopped: router WAN check -> red',(lang)=>{
  const {o}=view({lang,scn:'off',mutate:({status})=>{status.wan_diagnosis={time:status.time,enabled:true,verdict:'WAN',code:'WAN-DOWN',confidence:930};}});
  assert.equal(o.lamp,'r','main '+o.lamp+' '+o.title);
});
test('Auto on: the main lamp stays green (unchanged)',(lang)=>{
  const {o,ai}=view({lang,scn:'ok'});assert.equal(o.lamp,'g',o.title);assert.equal(ai.lamp,'g',ai.text);
});
// ---- 4. Auto requested ON but stuck: main lamp GREY with a warning (owner rule 07.11.2026) ----
const held=(code,route)=>({status})=>{const ac=status.auto_control,n=status.native_failover;
  ac.pair_phase='HELD';ac.failure={code,time:status.time};n.state='BLOCKED';n.blockers=[code];
  if(route==='reserve')status.channel_path.active_profile_id=n.target;
  if(route===null){status.channel_path.active_profile_id=null;status.channel_path.kernel_policy_verified=false;status.channel_path.confirmed=false;}};
const STUCK_TITLE=(ru,why,via)=>new RegExp('^'+(ru?'Auto не работает: '+why.ru+(via?', интернет через '+(via==='primary'?'основной канал':'резерв'):''):'Auto is not working: '+why.en+(via?', internet via the '+via:''))+'$');
const BLOCKED_WHY={ru:'заблокирован',en:'blocked'},WAIT_WHY={ru:'ждёт дольше 3 мин',en:'waiting for over 3 min'},REC_WHY={ru:'нужно восстановление',en:'recovery needed'},SOR_WHY={ru:'остановлен на резерве',en:'stopped on the reserve'};
function stuckMain(o,ru,why,via,code){
  assert.equal(o.lamp,'n','main grey, not green: '+o.lamp+' '+o.title);assert.equal(o.key,'auto-stuck','key '+o.key);assert.equal(o.icon,'⚠','warning icon');
  assert(STUCK_TITLE(ru,why,via).test(o.title),'title: '+o.title);
  if(code)assert(o.sub.indexOf(code)>=0,'the line names the code '+code+': '+o.sub);
  assert((ru?/при сбое канала переключения не будет/:/nothing switches if a channel fails/).test(o.sub),'the line says Auto will not switch: '+o.sub);
}
test('fresh stuck: HELD + BLOCKED RESERVE-NOT-CONNECTED, internet via the primary -> grey warning at once',(lang,ru)=>{
  const {o,ai}=view({lang,scn:'ok',mutate:held('RESERVE-NOT-CONNECTED')});
  stuckMain(o,ru,BLOCKED_WHY,'primary','RESERVE-NOT-CONNECTED');
  assert.equal(ai.key,'stuck','the Auto lamp stays red "recovery needed": '+ai.key);assert.equal(ai.lamp,'r');
});
test('fresh stuck on the reserve: HELD + BLOCKED, internet via the reserve',(lang,ru)=>{
  const {o}=view({lang,scn:'ok',mutate:held('RESERVE-NOT-CONNECTED','reserve')});
  stuckMain(o,ru,BLOCKED_WHY,'reserve','RESERVE-NOT-CONNECTED');
});
test('fresh stuck: HELD PAIR-RECOVERY-REQUIRED -> grey "recovery needed" with the code',(lang,ru)=>{
  const {o}=view({lang,scn:'ok',mutate:held('PAIR-RECOVERY-REQUIRED')});
  stuckMain(o,ru,REC_WHY,'primary','PAIR-RECOVERY-REQUIRED');
});
test('stuck, carrying channel not reported: grey warning without a channel (internet not proven)',(lang,ru)=>{
  const {o}=view({lang,scn:'ok',mutate:held('RESERVE-NOT-CONNECTED',null)});
  stuckMain(o,ru,BLOCKED_WHY,null,'RESERVE-NOT-CONNECTED');
});
test('fresh transient vs stuck: PAIR-READINESS-CHANGED with the route kept is green at 0..170 s, grey warning after 180 s',(lang,ru)=>{
  const c=clocked({lang,scn:'ok',mutate:held('PAIR-READINESS-CHANGED')});
  for(const t of [0,60,170]){const v=c.at(t);assert.equal(v.o.lamp,'g','t='+t+': a short wait is not grey: '+v.o.lamp+' '+v.o.title);
    assert.notEqual(v.o.key,'auto-stuck');assert.equal(v.light.key,'unknown');assert((ru?/^Обновление данных$/:/^Updating data$/).test(v.light.title),'t='+t+' '+v.light.title);}
  const v=c.at(185);stuckMain(v.o,ru,WAIT_WHY,'primary','PAIR-READINESS-CHANGED');
});
for(const code of ['OBSERVATION-STALE','KERNEL-POLICY-UNVERIFIED'])test('every transient code waits: '+code+' grey warning only after 180 s',(lang,ru)=>{
  const c=clocked({lang,scn:'ok',mutate:held(code)});
  assert.notEqual(c.at(0).o.lamp,'n','t=0 not grey');assert.notEqual(c.at(175).o.key,'auto-stuck','t=175 not stuck');
  stuckMain(c.at(181).o,ru,WAIT_WHY,'primary',code);
});
test('the wait clears after 180 s: RUNNING again -> green, the timer restarts',(lang)=>{
  const c=clocked({lang,scn:'ok',mutate:held('PAIR-READINESS-CHANGED')});c.at(0);assert.equal(c.at(200).o.key,'auto-stuck');
  const st=c.p.status;Object.assign(st.auto_control,{pair_phase:'RUNNING',failure:null});Object.assign(st.native_failover,{state:'OBSERVING',blockers:[],readiness_verified:true,certified:true});
  let v=c.at(204);assert.equal(v.o.lamp,'g','internet works with Auto on: '+v.o.title);assert.equal(v.ai.lamp,'g');
  Object.assign(st.auto_control,{pair_phase:'HELD'});Object.assign(st.native_failover,{state:'BLOCKED',blockers:['PAIR-READINESS-CHANGED']});
  v=c.at(210);assert.notEqual(v.o.key,'auto-stuck','a new short wait starts its own 180 s: '+v.o.title);
});
test('stuck + carrying channel proven failed -> red (Auto will not switch)',(lang,ru)=>{
  const {o}=view({lang,scn:'ok',mutate:({status})=>{held('RESERVE-NOT-CONNECTED')({status});bad(status.profiles[0]);}});
  assert.equal(o.lamp,'r','main '+o.lamp+' '+o.title);assert.equal(o.icon,'✕');
  assert((ru?/Auto не работает/:/Auto is not working/).test(o.sub),'the line says Auto is not working: '+o.sub);
});
test('stuck + both channels proven failed -> red',(lang)=>{
  const {o}=view({lang,scn:'ok',mutate:({status})=>{held('RESERVE-NOT-CONNECTED')({status});status.profiles.forEach(bad);}});
  assert.equal(o.lamp,'r','main '+o.lamp+' '+o.title);assert.equal(o.key,'both-down');
});
test('stuck + router WAN check: no internet -> red',(lang)=>{
  const {o}=view({lang,scn:'ok',mutate:({status})=>{held('RESERVE-NOT-CONNECTED')({status});status.wan_diagnosis={time:status.time,enabled:true,verdict:'WAN',code:'WAN-DOWN',confidence:930};}});
  assert.equal(o.lamp,'r','main '+o.lamp+' '+o.title);assert.equal(o.key,'wan-down');
});
test('stuck + stale data -> grey "No fresh data" (?), not the stuck warning',(lang,ru)=>{
  const {o}=view({lang,scn:'ok',mutate:({status})=>{held('RESERVE-NOT-CONNECTED')({status});const old=400;status.time-=old;status.native_failover.time-=old;status.profiles.forEach(p=>{p.time-=old;if(p.ping)p.ping.time-=old;});}});
  assert.equal(o.lamp,'n');assert.equal(o.icon,'?','stale grey: '+o.title);assert((ru?/Нет свежих данных/:/No fresh data/).test(o.title),'title: '+o.title);
});
test('stuck wait beyond 180 s, then the router data goes stale -> grey "No fresh data" (?)',(lang,ru)=>{
  const c=clocked({lang,scn:'ok',mutate:held('PAIR-READINESS-CHANGED')});c.at(0);assert.equal(c.at(190).o.key,'auto-stuck');
  const st=c.p.status,old=400;st.time-=old;st.native_failover.time-=old;st.profiles.forEach(p=>{p.time-=old;if(p.ping)p.ping.time-=old;});
  c.p.T.snap();const o=c.p.T.overall();
  assert.equal(o.lamp,'n');assert.equal(o.icon,'?','stale wins over stuck: '+o.title);assert((ru?/Нет свежих данных/:/No fresh data/).test(o.title),'title: '+o.title);
});
// ---- 5. STOPPED-ON-RESERVE and a stopped controller (alpha11 check) ----
const sor=requested=>({status})=>{const n=status.native_failover;n.state='STOPPED-ON-RESERVE';n.blockers=[];status.channel_path.active_profile_id=n.target;
  if(requested==='on')Object.assign(status.auto_control,{requested:'on',pair_phase:'RUNNING',failure:null});};
test('Stop on the reserve (requested off, STOPPED-ON-RESERVE, no blockers): "Auto is off, internet via the reserve" is correct',(lang,ru)=>{
  const {o,ai}=view({lang,scn:'off',mutate:sor('off')});
  assert.equal(o.lamp,'n');assert.equal(o.key,'auto-off');assert.equal(o.icon,'○');
  assert((ru?/^Auto выключен, интернет через резерв$/:/^Auto is off, internet via the reserve$/).test(o.title),'title: '+o.title);
  assert.equal(ai.key,'off','Auto lamp: '+ai.text);
});
test('Auto ON but the controller is STOPPED-ON-RESERVE: not "Auto is off" - grey warning "stopped on the reserve"',(lang,ru)=>{
  const {o,ai,light}=view({lang,scn:'ok',mutate:sor('on')});
  assert.notEqual(light.key,'off','the light is not "Auto is off": '+light.title);assert.notEqual(ai.key,'off','Auto lamp: '+ai.text);
  assert(!OFF_WORDS(ru).test(o.title),'main: '+o.title);
  stuckMain(o,ru,SOR_WHY,'reserve','STOPPED-ON-RESERVE');
});
test('Auto ON (RUNNING) but the controller reports STOPPED: a short wait first, never "Auto is off"; grey warning after 180 s',(lang,ru)=>{
  const c=clocked({lang,scn:'ok',mutate:({status})=>{status.native_failover.state='STOPPED';status.native_failover.blockers=[];}});
  let v=c.at(0);
  assert.notEqual(v.light.key,'off','light: '+v.light.title);assert.notEqual(v.ai.key,'off','Auto lamp: '+v.ai.text);
  assert(!OFF_WORDS(ru).test(v.o.title),'main: '+v.o.title);assert.notEqual(v.o.lamp,'n','a short wait is not grey: '+v.o.title);
  v=c.at(185);stuckMain(v.o,ru,WAIT_WHY,'primary','STOPPED');
  assert(!OFF_WORDS(ru).test(v.ai.text),'Auto lamp: '+v.ai.text);
});
if(failures.length){console.log('FAILED: '+failures.join(', '));process.exit(1);}
console.log('PASS: alpha12 lamp fixes ('+passed+' checks)');
