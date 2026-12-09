// a12-97 (owner decision 27.11.2026 «модуль Авто задействовать не будем — отключи заглушкой»; review CRITIC-96 B-05), on the SHIPPED page:
// Auto is off in this release - no press of the page sends native_start (the Auto switch, Retry, the wizard, the mode switch «GL», the
// return to GL, the failure test); the «start Auto after the return» box is gone; the page says it as «VPN-INST-187 (005-003-187) — ...»;
// Stop of an Auto left running by an older version still works; the return to GL itself still works.
'use strict';
const fs=require('fs'),path=require('path'),assert=require('assert');
const {load,ROOT}=require('./approved_page');
const strip=h=>String(h).replace(/<[^>]*>/g,'').replace(/\s+/g,' ');  // tags out without spaces: «VPN-INST-187 (005-003-187) — …» as shown
const ERRDB=fs.readFileSync(path.join(ROOT,'router/files/www/luci-static/resources/homensai-vpn/errdb.txt'),'utf8');
const flush=()=>new Promise(r=>setTimeout(r,30));
const ROOTN={contains:()=>true,querySelector:()=>null,querySelectorAll:()=>[],appendChild(){}};
const click=(P,act,v)=>(P.T.HV.root=P.T.HV.root||ROOTN,P.T.onClick({target:{closest:()=>({dataset:{act,v},getAttribute:k=>k==='data-v'?v:null})},preventDefault(){}}));
const LINE={ru:/VPN-INST-187 \(005-003-187\) — Auto отключён в этой версии/,en:/VPN-INST-187 \(005-003-187\) — Auto is off in this version/};
const starts=P=>P.calls.filter(c=>c.method==='native_start'||c.method==='native_trial_start').length+(P.c.fixtureCalls||[]).filter(c=>c.method==='native_start').length;
function page(lang,opts){const P=load(Object.assign({lang,autoRetired:true},opts||{}));P.T.ERRDB(ERRDB);P.T.snap();return P;}
const last=P=>P.modals[P.modals.length-1]||{};

(async()=>{
  // the shipped value (approved_page.js lifts the stub for the older tests; this test checks what ships)
  assert.strictEqual(load().c.HV_SHIPPED_AUTO_RETIRED,true,'the shipped page has Auto OFF (AUTO_RETIRED = true)');
  const src=fs.readFileSync(path.join(ROOT,'router/ui/core.js'),'utf8');
  assert(/var AUTO_RETIRED=true,/.test(src),'router/ui/core.js ships AUTO_RETIRED = true');
  for(const lang of ['ru','en']){
    // ---------- the Auto switch (band, console), Auto off ----------
    {
      const P=page(lang,{scn:'off'});
      P.T.toggleAuto();click(P,'auto');await flush();
      assert.equal(starts(P),0,lang+' the Auto switch sends no native_start');
      const m=last(P);
      assert(m.body&&m.body.includes('data-auto-retired="VPN-INST-187"')&&LINE[lang].test(strip(m.body)),lang+' the press says Auto is off: code (numeric code) — decoding');
      assert(m.body.includes('data-code="AUTO-RETIRED"'),lang+' the code opens its card');
      assert.equal(P.T.codeText('AUTO-RETIRED').indexOf('VPN-INST-187 (005-003-187) AUTO-RETIRED — '),0,lang+' the catalogue gives the numeric code and decoding');
      // the failure test needs a running Auto: says the stub, sends nothing
      P.T.faultTest();await flush();
      assert(!P.calls.some(c=>c.method==='fault_start')&&LINE[lang].test(strip(last(P).body||'')),lang+' the failure test says Auto is off');
      // the band says it while no old Auto runs
      assert(LINE[lang].test(strip(P.T.B['sh.bandr']())),lang+' the band says Auto is off');
    }
    // ---------- an Auto left running by an older version can still be stopped ----------
    {
      const P=page(lang);  // the fixture: Auto runs
      P.T.toggleAuto();
      const m=last(P);const b=(m.buttons||[]).find(x=>x.cls==='danger');
      assert(b,lang+' Stop asks first');b.fn();await flush();
      assert(P.c.fixtureCalls.some(c=>c.method==='native_stop'),lang+' Stop is sent');
      assert.equal(starts(P),0,lang+' never a start');
      assert(P.T.B['sh.bandr']().includes('data-act="ovautostop"'),lang+' «Стоп Авто» stays for a running old Auto');
    }
    // ---------- the mode switch: «Свой VPN» / «GL»; «GL» while GL leads starts nothing ----------
    {
      const P=page(lang,{scn:'off',answers:{ownvpn_status:()=>({mode:'off',settings:{}})}});
      P.T.OVS.t=0;P.T.B.ovcard();await flush();P.T.snap();
      const sw=P.T.B.ovset();
      assert(/data-v="gl"[^>]*>GL<\/button>/.test(sw)&&!/GL \+ (Авто|Auto)/.test(sw),lang+' the switch is «Свой VPN» / «GL»');
      click(P,'ovmode','gl');await flush();
      const m=last(P);
      assert(LINE[lang].test(strip(m.body||''))&&!(m.buttons||[]).some(b=>typeof b.fn==='function'),lang+' «GL» while GL leads only says so - no «Запустить Auto»');
      assert.equal(starts(P),0,lang+' the switch sends no native_start');
    }
    // ---------- the return to GL: no Auto box, return still works, nothing starts after it ----------
    {
      let mode='on';
      const P=page(lang,{scn:'off',answers:{ownvpn_status:()=>({mode,settings:{hold_gl:true}}),ownvpn:a=>{mode='off';return {done:true,code:'VPN-OWN-163'};}}});
      P.c.setTimeout=fn=>setTimeout(fn,0);
      P.T.OVS.t=0;P.T.B.ovcard();await flush();P.T.snap();
      P.T.ovReturnAsk({auto:true,action:'restore'});  // even an old caller asking for Auto gets none
      const m=last(P);
      assert(m.body&&!m.body.includes('data-ret-auto')&&!/(запустить|Start) Auto/.test(strip(m.body)),lang+' no «start Auto after the return» box');
      assert(LINE[lang].test(strip(m.body)),lang+' the return question says Auto is off with its code');
      (m.buttons||[]).find(b=>b.cls==='pri').fn({querySelector:s=>s==='[data-ret-auto]'?{checked:true}:null});
      for(let i=0;i<20;i++)await flush();
      const rs=P.calls.find(c=>c.method==='ownvpn');
      assert(rs&&rs.args[0]==='restore',lang+' the return to GL is sent');
      for(let i=0;i<10;i++){P.T.OVS.t=0;P.T.B.ovcard();await flush();}
      assert.equal(starts(P),0,lang+' nothing starts Auto after the return');
    }
    // ---------- the wizard («Надстройка над GL»): the start button is kept, disabled, with the code ----------
    {
      const P=page(lang,{scn:'off'});const T=P.T;
      T.HV.wiz=true;T.HV.wmode=null;T.snap();
      const choice=T.wizard();
      assert(LINE[lang].test(strip(choice)),lang+' the mode choice says Auto is off');
      T.HV.wmode='gl';T.HV.step=4;T.snap();
      const w=T.wizard();
      assert(/data-act="wstart" id="wstart-off" disabled data-auto-retired-btn/.test(w)&&!/id="wstart"/.test(w),lang+' «Включить Auto» kept, disabled');
      assert(LINE[lang].test(strip(w)),lang+' step 4 says Auto is off with its code');
      click(P,'wstart');await flush();
      assert.equal(starts(P),0,lang+' the wizard sends no native_start');
    }
  }
  console.log('test_a1297_auto_stub_ui OK');
})().catch(e=>{console.error(e);process.exit(1);});
