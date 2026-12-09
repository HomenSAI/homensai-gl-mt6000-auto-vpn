// a12-108 owner decisions 29.11 ~19:54 for the page (the backend part - the risk confirmation of set:ovpn_* - is tested in both twins by
// router/ownvpn/tests/test_ov_ui95.py OvpnRiskConfirmation):
//  (b) quick successive «saved at once» toggles go into a QUEUE instead of the router's 2-s refusal (RPC-RATE-LIMIT of setup_response):
//      the second write is sent automatically when the gap passes, a later value of a queued toggle replaces it, the page says «в очереди»;
//      a RPC-RATE-LIMIT answer puts the write back (at most 3 times) instead of failing and rolling the toggle back;
//  (c) the GL wizard step 3: its toggles are saved only by the final save of step 4 (never at once, dropped by «Пропустить»), and the
//      step's texts say so instead of «сохраняется сразу».
// usage: node router/tests/test_a12108_owner_ui.js
'use strict';
const assert=require('assert');
const {load,strip}=require('./approved_page');
const flush=()=>new Promise(r=>setTimeout(r,30));

(async()=>{
  for(const lang of ['ru','en']){
    const W=(a,b)=>lang==='ru'?a:b;
    // ---------- (b) the queue ----------
    {
      const P=load({lang});
      const timers=[];P.c.setTimeout=(fn,ms)=>{timers.push({fn,ms});return timers.length;};
      const sr=()=>P.calls.filter(c=>c.method==='setup_response');
      let done1=false,done2=false;
      P.T.saveImmediate('fast',true).then(()=>{done1=true;});
      assert.strictEqual(sr().length,1,lang+' queue: the first toggle is written at once');
      P.T.saveImmediate('pick',false).then(()=>{done2=true;});
      P.T.saveImmediate('pick',true);  // a later value of the queued toggle replaces it
      assert.strictEqual(sr().length,1,lang+' queue: the second toggle waits (no refusal from the router)');
      assert(P.T.saveQueued('pick'),lang+' queue: pick is queued');
      assert(P.toasts.some(m=>m.includes(W('В очереди','Queued'))),lang+' queue: the page says «в очереди»');
      for(let i=0;i<4;i++)await flush();
      assert(done1,lang+' queue: the first write finished');
      assert.strictEqual(sr().length,1,lang+' queue: still waiting for the gap');
      const tm=timers.filter(x=>x.ms>1000&&x.ms<=2100);
      assert(tm.length>=1,lang+' queue: a timer for the rest of the 2-s gap');
      tm[tm.length-1].fn();
      assert.strictEqual(sr().length,2,lang+' queue: the queued toggle is written automatically after the gap');
      assert.deepStrictEqual(sr()[1].args,[P.T.HV.inv.settings.response_metric||'icmp-1.1.1.1',true],lang+' queue: with its LAST value');
      assert.strictEqual(sr()[1].params[1],'server_pick',lang+' queue: the right option');
      for(let i=0;i<4;i++)await flush();
      assert(done2&&!P.T.saveQueued('pick'),lang+' queue: done and nothing left');
      assert(!P.modals.length,lang+' queue: no refusal shown');
    }
    // ---------- (b) a RPC-RATE-LIMIT answer is queued again, at most 3 times ----------
    {
      let n=0;
      const P=load({lang,answers:{setup_response:()=>(++n<=2?{saved:false,code:'RPC-RATE-LIMIT'}:{saved:true})}});
      const timers=[];P.c.setTimeout=(fn,ms)=>{timers.push({fn,ms});return timers.length;};
      P.T.draft().fast=true;
      let fin=false;P.T.saveImmediate('fast',true).then(()=>{fin=true;});
      for(let r=0;r<3;r++){for(let i=0;i<4;i++)await flush();const tm=timers.filter(x=>x.ms>1000);if(tm.length)tm[tm.length-1].fn();timers.length=0;}
      for(let i=0;i<4;i++)await flush();
      assert.strictEqual(n,3,lang+' rate limit: written again until it passed');
      assert(fin,lang+' rate limit: finished');
      assert(!P.modals.some(o=>/RPC-RATE-LIMIT/.test(strip(o.body))),lang+' rate limit: never shown as a refusal while it is queued again');
      assert.strictEqual(P.T.draft().fast,true,lang+' rate limit: the toggle was not rolled back');
      let m=0;
      const Q=load({lang,answers:{setup_response:()=>{m++;return {saved:false,code:'RPC-RATE-LIMIT'};}}});
      const qt=[];Q.c.setTimeout=(fn,ms)=>{qt.push({fn,ms});return qt.length;};
      Q.T.saveImmediate('fast',true);
      for(let r=0;r<6;r++){for(let i=0;i<4;i++)await flush();const tm=qt.filter(x=>x.ms>1000);if(tm.length)tm[tm.length-1].fn();qt.length=0;}
      assert.strictEqual(m,4,lang+' rate limit: 1 write + 3 repeats, then it stops');
      assert(Q.modals.some(o=>/RPC-RATE-LIMIT/.test(strip(o.body))),lang+' rate limit: after the repeats the refusal is shown with its code');
    }
    // ---------- (c) the GL wizard step 3 ----------
    {
      const P=load({lang});
      const sr=()=>P.calls.filter(c=>c.method==='setup_response');
      P.T.HV.wiz=true;P.T.HV.wmode='gl';P.T.HV.step=3;
      const html=P.T.wizard();
      assert(!html.includes('Сохраняется сразу')&&!html.includes('Saved at once'),lang+' wizard: step 3 never says «saved at once»');
      assert(html.includes(W('Сохраняется только кнопкой сохранения на шаге 4 мастера.','Saved only by the save button of step 4 of the wizard.')),lang+' wizard: says when it is saved');
      await P.T.saveOrWiz('fast',true);
      assert.strictEqual(sr().length,0,lang+' wizard: a toggle is not written at once');
      assert.strictEqual(P.T.HV.wizPend.fast,true,lang+' wizard: kept for the final save');
      await P.T.wizardSkip();
      assert.strictEqual(Object.keys(P.T.HV.wizPend).length,0,lang+' wizard: «Пропустить» drops it');
      assert.strictEqual(sr().length,0,lang+' wizard: nothing written after «Пропустить»');
      P.T.HV.wiz=true;await P.T.saveOrWiz('pick',false);
      P.T.wizPendFlush();
      assert.strictEqual(sr().length,1,lang+' wizard: the final save writes it');
      assert.strictEqual(sr()[0].params[1],'server_pick',lang+' wizard: the right option');
      P.T.HV.wiz=false;
      const Q=load({lang});Q.T.HV.wiz=false;await Q.T.saveOrWiz('fast',true);
      assert.strictEqual(Q.calls.filter(c=>c.method==='setup_response').length,1,lang+' settings page: saved at once as before');
      // the settings page keeps its own words
      assert(Q.T.wizOnce('x Сохраняется сразу. y Saved at once.')===W('x Сохраняется только кнопкой сохранения на шаге 4 мастера. y Saved only by the save button of step 4 of the wizard.','x Сохраняется только кнопкой сохранения на шаге 4 мастера. y Saved only by the save button of step 4 of the wizard.'),lang+' wizOnce');
    }
  }
  console.log('PASS: a12-108 owner UI decisions - the save queue instead of the 2-s refusal, the wizard step 3 saved only at the end');
})().catch(e=>{console.error(e);process.exit(1);});
