// a12-72 (owner 23.11.2026 17:00, «мы забираем на себя всё»): the visible «Свой VPN» / "Own VPN" card on the home page and the Channels
// tab. It SHOWS the state (Off / On / Switching / no data) and WHO runs VPN now (GL or the HomenS.AI module) from the read RPC
// ownvpn_status, links to the Help topic own-vpn and has ONE button that only opens the existing window (data-act="ownvpn"): the
// owner's own warning and confirmation are never skipped. Everything from the router is escaped.
'use strict';
const assert=require('assert');
const {load}=require('./approved_page');
const flush=()=>new Promise(r=>setTimeout(r,30));
const ST=(over)=>Object.assign({mode:'off',code:'VPN-OWN-129',full_control:{setting:false,consent:0,warning_version:1,allowed:false,code:'VPN-OWN-129'}},over||{});
(async()=>{
  for(const lang of ['ru','en']){
    const ru=lang==='ru';
    // a12-82 (owner 26.11 decision 23, rewritten): the separate «Свой VPN» card left the main page - the state band carries the mode
    // switch and who runs VPN (sh.state + sh.bandr of the one information module); the card builder below stays for its readings
    const p=load({lang});
    const home=p.T.pages.home();
    assert(home.includes('data-b="sh.state"')&&home.includes('data-b="sh.bandr"')&&!home.includes('data-b="ovcard"'),lang+' state band on the home page, no old card');
    // before the first answer and the module off: GL runs VPN
    let h=p.T.B.ovcard();
    assert(h.includes('data-act="ownvpn"')&&h.includes('data-h="own-vpn"'),lang+' button and help link');
    assert(h.includes(ru?'Свой VPN':'Own VPN'),lang+' title');
    await flush();
    // a failed read: no data, never a claim
    h=p.T.B.ovcard();
    assert(/data-ov-lead="(unknown|gl)"/.test(h),lang+' no claim without data');
    // the router answers: off -> GL leads
    const q=load({lang,answers:{ownvpn_status:()=>ST()}});
    q.T.B.ovcard();await flush();
    h=q.T.B.ovcard();
    assert(h.includes('data-ov-lead="gl"')&&h.includes('data-ov-chip="gl"')&&h.includes(ru?'Выкл':'Off'),lang+' off: GL leads');
    assert(h.includes(ru?'включить его может только владелец':'only the owner can turn it on'),lang+' owner only');
    assert(q.calls.some(c=>c.method==='ownvpn_status'||c.method==='ownvpn_state'),lang+' read RPC used');
    assert(!q.calls.some(c=>c.method==='ownvpn'),lang+' the card never writes');
    // confirmed but not enabled: says what is left
    const c=load({lang,answers:{ownvpn_status:()=>ST({full_control:{setting:true,consent:1,warning_version:1,allowed:true,code:null}})}});
    c.T.B.ovcard();await flush();h=c.T.B.ovcard();
    assert(h.includes(ru?'Подтверждение есть':'The confirmation is saved')&&h.includes('data-ov-lead="gl"'),lang+' confirmed, still GL');
    // on: the module leads, the lamp is green
    // a12-94 A-04: green only while a tunnel of the module really carries (the mode alone is not enough)
    const CAR={channels:[{channel:'c1',role:'pair',tunnel:'t1',kind:'wg',server:'s1'}],tunnels:[{tunnel:'t1',dev:'wg0',server:'s1',fails:0}]};
    const on=load({lang,answers:{ownvpn_status:()=>ST(Object.assign({mode:'on',code:'VPN-OWN-051',gl_failover:{running:[],profiles:'abc',changed:false}},CAR))}});
    on.T.B.ovcard();await flush();h=on.T.B.ovcard();
    assert(h.includes('data-ov-lead="own"')&&h.includes(ru?'модуль HomenS.AI':'the HomenS.AI module')&&h.includes(ru?'Вкл':'On'),lang+' on: the module leads');
    assert(on.T.LAMP.own()==='g'&&!h.includes('data-ov-glfail'),lang+' green lamp, no GL competitor');
    const bare=load({lang,answers:{ownvpn_status:()=>ST({mode:'on'})}});bare.T.B.ovcard();await flush();
    assert(bare.T.LAMP.own()==='n',lang+' A-04: the mode on without a carrying tunnel is never green');
    const dead=load({lang,answers:{ownvpn_status:()=>ST({mode:'on',channels:CAR.channels,tunnels:[{tunnel:'t1',dev:'wg0',server:'s1',fails:3}]})}});dead.T.B.ovcard();await flush();
    assert(dead.T.LAMP.own()==='r',lang+' A-04: all servers dead = red');
    // on, and GL own scripts run: the two-owners warning with the code
    const two=load({lang,answers:{ownvpn_status:()=>ST({mode:'on',gl_failover:{running:['vpn-failover-watcher.sh'],profiles:'abc',changed:false}})}});
    two.T.B.ovcard();await flush();h=two.T.B.ovcard();
    assert(h.includes('data-ov-glfail')&&h.includes('VPN-OWN-152'),lang+' two owners: code 152');
    // switching
    const sw=load({lang,answers:{ownvpn_status:()=>ST({mode:'restoring'})}});
    sw.T.B.ovcard();await flush();h=sw.T.B.ovcard();
    assert(h.includes('data-ov-lead="switching"')&&sw.T.LAMP.own()==='y'&&h.includes(ru?'GL…':'GL…'),lang+' switching: yellow');
    // an answer of the wrong shape is no data, never an error; markup from the router is not trusted (the chip/lead come from fixed words)
    const bad=load({lang,answers:{ownvpn_status:()=>['<b>x</b>']}});
    bad.T.B.ovcard();await flush();h=bad.T.B.ovcard();
    assert(!h.includes('<b>x</b>')&&h.includes('data-ov-lead="unknown"'),lang+' wrong shape = no data (Fable a1280 M1: never «GL leads»)');
  }
  console.log('PASS a12-72 own VPN card');
})().catch(e=>{console.error(e);process.exit(1);});
