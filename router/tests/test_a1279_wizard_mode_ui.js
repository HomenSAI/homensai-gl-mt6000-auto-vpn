// a12-79 (owner 25.11.2026): the first question of the wizard is the mode - «Свой VPN» or «Надстройка над GL + Авто» - with what each does;
// each answer has its own branch. The «Свой VPN» branch: router check, how it works + the bridge option, enabling through the window with the
// warning (never confirmed for the owner, Auto never started). The GL branch is the earlier wizard (its own tests).
'use strict';
const assert=require('assert');
const {load}=require('./approved_page');
const flush=()=>new Promise(r=>setTimeout(r,30));
const ROOT={contains:()=>true,querySelector:()=>null,querySelectorAll:()=>[],appendChild(){},removeAttribute(){},setAttribute(){},getAttribute:()=>null,classList:{add(){},remove(){},toggle(){},contains:()=>false},style:{},innerHTML:'',className:''};
const act=(P,a,v)=>(P.T.HV.root=P.T.HV.root||ROOT,P.T.onClick({target:{closest:()=>({dataset:{act:a,v},getAttribute:()=>v||null})},preventDefault(){}}));
(async()=>{
  for(const lang of ['ru','en']){
    const ru=lang==='ru';
    // owner 25.11: the terms come first (once), only the owner ticks them; then the mode
    const t0=load({scn:'first',lang,wmode:null});t0.T.HV.wiz=true;t0.T.HV.step=1;t0.T.snap();
    let w=t0.T.wizard();
    assert(w.includes('data-wiz-branch="terms"')&&w.includes('data-act="wterms"')&&/id="wterms" disabled/.test(w),lang+' the terms first, the button off until ticked');
    assert(!/class="wacc[^"]*"[^>]*checked/.test(w),lang+' never pre-ticked');
    act(t0,'wterms');await flush();
    assert(!t0.calls.some(c=>c.method==='terms_accept'),lang+' nothing accepted without the ticks');
    const p=load({scn:'first',lang,wmode:null,mutate:({settings})=>{settings.terms_version='2';}});
    p.T.HV.wiz=true;p.T.HV.step=1;p.T.snap();
    w=p.T.wizard();
    assert(w.includes('data-wiz-branch="choice"'),lang+' the first page is the choice');
    assert(w.includes('data-act="wmode" data-v="own"')&&w.includes('data-act="wmode" data-v="gl"'),lang+' two modes');
    assert(w.includes(ru?'Свой VPN':'Own VPN')&&w.includes(ru?'Надстройка над GL':'On top of GL'),lang+' named');
    assert(w.includes(ru?'золотое правило':'the golden rule')&&w.includes(ru?'Мост':'The bridge'),lang+' explains what each does');
    // own branch
    act(p,'wmode','own');
    assert.equal(p.T.HV.wmode,'own');assert.equal(p.T.HV.step,1);
    w=p.T.wizard();
    assert(w.includes('data-wiz-branch="own"')&&w.includes('VPN-OWN-044'),lang+' own step 1: router check and the board gate');
    p.T.HV.step=2;w=p.T.wizard();
    assert(w.includes('data-act="wbridge"')&&w.includes(' checked'),lang+' the bridge option, on by default');
    assert(w.includes(ru?'Kill switch':'Kill switch')&&w.includes(ru?'6 входов OpenVPN':'6 OpenVPN logins'),lang+' how it works');
    act(p,'wbridge');assert.equal(p.T.HV.wbridge,false,lang+' the option toggles');
    p.T.HV.step=3;w=p.T.wizard();  // a12-107 (owner 29.11 13:02): the step «Надёжность» - the USB stick choice and why
    assert(w.includes('data-wiz-usb')&&w.includes('data-act="wusb"')&&!w.includes('data-act="wownstart"'),lang+' the reliability step before the enabling');
    p.T.HV.step=4;w=p.T.wizard();
    assert(w.includes('data-act="wownstart"')&&w.includes('data-act="wownsave"'),lang+' enabling or save only');
    assert(!w.includes('data-act="wstart"'),lang+' no Auto start in the own branch');
    act(p,'wownsave');
    for(let i=0;i<10&&!p.calls.some(c=>c.method==='ownvpn');i++)await flush();
    const set=p.calls.find(c=>c.method==='ownvpn');
    assert(set&&set.args[0]==='set:bridge'&&set.args[1]===0,lang+' the bridge choice saved in the module');
    assert(!p.calls.some(c=>c.method==='native_start'||c.method==='terms_accept'),lang+' Auto never started, terms never accepted');
    // back from step 1 of a branch returns to the choice
    const q=load({scn:'first',lang,wmode:'gl'});q.T.HV.wiz=true;q.T.HV.step=1;q.T.snap();
    act(q,'wprev');assert.equal(q.T.HV.wmode,null,lang+' back to the choice');
  }
  console.log('PASS a12-79 wizard: the mode first, two branches');
})().catch(e=>{console.error(e);process.exit(1);});
