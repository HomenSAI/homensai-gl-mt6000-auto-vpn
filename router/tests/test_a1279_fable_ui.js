// a12-79 Fable review (25.11.2026): H1 - after «enable» (VPN-OWN-135, the start runs in the background) the mode is still «off»: that is no
// failure, the page waits; a refusal answers at once with its own code. M5 - an unconfirmed warning opens the window BEFORE anything
// stops Auto. L1 - the terms come first (owner: always the terms first). The page never confirms or accepts anything for the owner.
'use strict';
const assert=require('assert');
const {load}=require('./approved_page');
const flush=()=>new Promise(r=>setTimeout(r,30));
const FC={setting:true,consent:1,warning_version:1,allowed:true,code:null};
const ST=(over)=>Object.assign({mode:'off',code:'VPN-OWN-129',full_control:FC},over||{});
const ROOT={contains:()=>true,querySelector:()=>null,querySelectorAll:()=>[],appendChild(){}};
const click=(P,v)=>(P.T.HV.root=P.T.HV.root||ROOT,P.T.onClick({target:{closest:()=>({dataset:{act:'ovmode',v},getAttribute:k=>k==='data-v'?v:null})},preventDefault(){}}));
const OFF=({status})=>{status.auto_control={requested:'off',requested_at:1,control_revision:'0'.repeat(31)+'1'};};  // Auto not running
const failed=P=>P.modals.some(m=>/не включился|did not switch on/.test(m.title||''));
(async()=>{
  for(const lang of ['ru','en']){
    // H1: enable accepted (135), the status still says off + enable 135 -> no failure window, the page keeps waiting
    const p=load({lang,mutate:OFF,answers:{ownvpn_status:()=>ST({enable:{code:'VPN-OWN-135'}}),ownvpn:()=>({done:true,code:'VPN-OWN-135'})}});
    p.T.B.ovcard();await flush();
    p.T.ovEnable();
    for(let i=0;i<6;i++)await flush();
    assert(p.calls.some(c=>c.method==='ownvpn'&&c.args[0]==='enable'),lang+' enable sent');
    assert(!failed(p),lang+' H1: no false «did not switch on» while the start runs');
    // a refusal answers at once with its own code (never the code of the GL return)
    const r=load({lang,mutate:OFF,answers:{ownvpn_status:()=>ST(),ownvpn:()=>({done:false,code:'VPN-OWN-048'})}});
    r.T.B.ovcard();await flush();
    r.T.ovEnable();
    for(let i=0;i<6;i++)await flush();
    const fm=r.modals.find(m=>/не включился|did not switch on/.test(m.title||''));
    assert(fm&&String(fm.body).includes('VPN-OWN-048')&&!String(fm.body).includes('VPN-OWN-139'),lang+' H1: the refusal code at once');
    // M5: not confirmed -> the window opens, Auto is not stopped, nothing enabled
    const m=load({lang,answers:{ownvpn_status:()=>ST({full_control:Object.assign({},FC,{consent:0})})}});
    m.T.B.ovcard();await flush();
    click(m,'own');
    for(let i=0;i<4;i++)await flush();
    assert(!m.calls.some(c=>c.method==='native_stop'||c.method==='ownvpn'),lang+' M5: Auto untouched, nothing enabled');
    // L1: terms not accepted -> the terms first; nothing stopped or enabled, nothing accepted for the owner
    const q=load({scn:'first',lang,answers:{ownvpn_status:()=>ST()}});
    q.T.B.ovcard();await flush();
    click(q,'own');
    for(let i=0;i<4;i++)await flush();
    assert(q.modals.some(x=>/Услови|[Tt]erms/.test((x.title||'')+String(x.body||''))),lang+' L1: the terms first');
    assert(!q.calls.some(c=>c.method==='native_stop'||c.method==='ownvpn'||c.method==='terms_accept'),lang+' L1: nothing done for the owner');
  }
  console.log('PASS a12-79 Fable review: enable wait, checks before Auto stop, terms first');
  process.exit(0);  // the enable wait polls every 3 s in the background - not needed past the asserts
})().catch(e=>{console.error(e);process.exit(1);});
