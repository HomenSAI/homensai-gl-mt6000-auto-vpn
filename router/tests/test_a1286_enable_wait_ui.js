// HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
// a12-86 (stand -83 26.11 21:32): «Свой VPN» pressed while GL still switches its VPN - the module answers VPN-OWN-135, then its status says
// mode off + enable VPN-OWN-310 (the press waits, the module enables by itself once GL is done, at most 10 min). The main page shows the
// wait (no «did not switch on» window, a toast with the code, the card says «Ждёт GL» with the code), the switch is not left busy (the
// owner can press «GL + Авто», which cancels the wait), and a press during the wait (answer 310) is no failure either. The final
// VPN-OWN-311 is a failure with its own code.
'use strict';
const assert=require('assert');
const {load,strip}=require('./approved_page');
const flush=()=>new Promise(r=>setTimeout(r,30));
const FC={setting:true,consent:1,warning_version:1,allowed:true,code:null};
const ST=(over)=>Object.assign({mode:'off',code:'VPN-OWN-129',full_control:FC},over||{});
const OFF=({status})=>{status.auto_control={requested:'off',requested_at:1,control_revision:'0'.repeat(31)+'1'};};  // Auto not running
const failed=P=>P.modals.find(m=>/не включился|did not switch on/.test(m.title||''));
(async()=>{
  for(const lang of ['ru','en']){
    const t=(ru,en)=>lang==='ru'?ru:en;
    // the press is accepted (135); the status then says off + 310: no failure, a toast with the code, the card shows the wait
    const p=load({lang,mutate:OFF,answers:{ownvpn_status:()=>ST({enable:{code:'VPN-OWN-310',t:1,wait:600}}),ownvpn:()=>({done:true,code:'VPN-OWN-135'})}});
    p.T.B.ovcard();await flush();
    p.T.ovEnable();
    for(let i=0;i<6;i++)await flush();
    assert(p.calls.filter(c=>c.method==='ownvpn'&&c.args[0]==='enable').length===1,lang+' one enable sent');
    assert(!failed(p),lang+' the wait is no failure');
    assert(p.toasts.some(x=>String(x).includes('VPN-OWN-310')),lang+' a toast with the code');
    const card=strip(p.T.B.ovcard());
    assert(card.includes(t('Ждёт GL','Waiting for GL'))&&card.includes('VPN-OWN-310'),lang+' the card shows the wait with its code');
    assert(card.includes(t('отменяет ожидание','cancels the wait')),lang+' the card says how to cancel');
    assert(!/data-ov-busy="1"/.test(p.T.B.ovcard()),lang+' the switch is not left busy');
    // a press during the wait answers 310 (done false): no failure either
    const q=load({lang,mutate:OFF,answers:{ownvpn_status:()=>ST({enable:{code:'VPN-OWN-310',t:1}}),ownvpn:()=>({done:false,code:'VPN-OWN-310'})}});
    q.T.B.ovcard();await flush();
    q.T.ovEnable();
    for(let i=0;i<6;i++)await flush();
    assert(!failed(q)&&q.toasts.some(x=>String(x).includes('VPN-OWN-310')),lang+' a press during the wait: toast, no failure');
    // the final 311 (the wait ran out): a failure with that code
    const r=load({lang,mutate:OFF,answers:{ownvpn_status:()=>ST({enable:{code:'VPN-OWN-311',t:2}}),ownvpn:()=>({done:true,code:'VPN-OWN-135'})}});
    r.T.B.ovcard();await flush();
    r.T.ovEnable();
    for(let i=0;i<6;i++)await flush();
    const fm=failed(r);
    assert(fm&&String(fm.body).includes('VPN-OWN-311'),lang+' 311 = failure with its code');
    assert(!strip(r.T.B.ovcard()).includes(t('Ждёт GL','Waiting for GL')),lang+' no wait on the card after 311');
  }
  console.log('PASS a12-86 main page: the enable wait for GL (VPN-OWN-310) shown, no false failure; 311 is a failure');
  process.exit(0);
})().catch(e=>{console.error(e);process.exit(1);});
