// a12-79 (owner 25.11.2026 08:30): ONE switch with two states on the «Свой VPN» card - «Свой VPN» (the HomenS.AI module runs VPN) or
// «GL + Авто» (control back to GL, then the product Auto); on GL a separate «Стоп Авто». A press is the owner's command; nothing is confirmed
// for him (a missing own-VPN confirmation opens the window with the warning). Every write goes through the same RPCs as the window.
'use strict';
const assert=require('assert');
const {load}=require('./approved_page');
const flush=()=>new Promise(r=>setTimeout(r,30));
const ST=(over)=>Object.assign({mode:'off',code:'VPN-OWN-129',full_control:{setting:true,consent:1,warning_version:1,allowed:true,code:null}},over||{});
const ROOT={contains:()=>true,querySelector:()=>null,querySelectorAll:()=>[],appendChild(){}};
const click=(P,v,act)=>(P.T.HV.root=P.T.HV.root||ROOT,P.T.onClick({target:{closest:()=>({dataset:{act:act||'ovmode',v},getAttribute:k=>k==='data-v'?v:null})},preventDefault(){}}));
(async()=>{
  for(const lang of ['ru','en']){
    const ru=lang==='ru';
    // GL leads: the switch shows «GL + Авто» pressed, «Свой VPN» not; the card itself never writes
    const g=load({lang,answers:{ownvpn_status:()=>ST()}});
    g.T.B.ovcard();await flush();let h=g.T.B.ovcard();
    assert(h.includes('data-ov-mode="gl"')&&h.includes('data-act="ovmode"'),lang+' the switch on the card');
    assert(/data-v="gl" aria-pressed="true"/.test(h)&&/data-v="own" aria-pressed="false"/.test(h),lang+' GL pressed');
    assert(h.includes(ru?'Свой VPN':'Own VPN')&&/data-v="gl"[^>]*>GL<\/button>/.test(h),lang+' two states named');
    assert(!g.calls.some(c=>c.method==='ownvpn'),lang+' rendering never writes');
    // press «Свой VPN»: a confirmation modal first, then (Auto not running in this fixture or stopped first) the enable RPC
    click(g,'own');
    assert(g.modals.length>=1,lang+' asks first');
    const m=g.modals[g.modals.length-1];
    assert(/Свой VPN|Own VPN/.test(m.title),lang+' the modal names the target');
    const go=m.buttons.find(b=>b.cls==='pri');go.fn();
    for(let i=0;i<10&&!g.calls.some(c=>c.method==='ownvpn');i++)await flush();
    const en=g.calls.find(c=>c.method==='ownvpn');
    // Auto running in the fixture -> it is stopped first (native_stop, the owner's command), else the enable goes at once
    assert(en?JSON.stringify(en.args)===JSON.stringify(['enable',0]):g.calls.some(c=>c.method==='native_stop'),lang+' stop Auto first or enable');
    // our VPN leads: press «GL + Авто» -> confirmation, then the return to GL (restore) through the same RPC
    const o=load({lang,answers:{ownvpn_status:()=>ST({mode:'on',code:'VPN-OWN-051'}),ownvpn:()=>({code:'VPN-OWN-163',done:true})}});
    o.T.B.ovcard();await flush();h=o.T.B.ovcard();
    assert(/data-v="own" aria-pressed="true"/.test(h)&&!h.includes('data-act="ovautostop"'),lang+' own pressed, no Auto stop button');
    click(o,'gl');
    const mg=o.modals[o.modals.length-1];
    assert(/GL/.test(mg.title),lang+' asks before the return');
    mg.buttons.find(b=>b.cls==='pri').fn();
    for(let i=0;i<10&&!o.calls.some(c=>c.method==='ownvpn');i++)await flush();
    const rs=o.calls.find(c=>c.method==='ownvpn');
    assert(rs&&rs.args[0]==='restore'&&rs.args[1]===0,lang+' restore through the same RPC');
    // switching / unknown: the buttons are disabled and a press only says to wait
    const s=load({lang,answers:{ownvpn_status:()=>ST({mode:'restoring'})}});
    s.T.B.ovcard();await flush();h=s.T.B.ovcard();
    assert(h.includes('data-ov-mode="switching"')&&/data-v="own"[^>]*disabled/.test(h),lang+' disabled while switching');
    click(s,'own');
    assert(!s.calls.some(c=>c.method==='ownvpn'),lang+' no write while switching');
  }
  console.log('PASS a12-79 own VPN mode switch');
})().catch(e=>{console.error(e);process.exit(1);});
