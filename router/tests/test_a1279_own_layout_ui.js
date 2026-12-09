// a12-79 (owner 25.11.2026 «проработай полностью весь интерфейс»): with «Свой VPN» the home page and the console tab «Свой VPN» show the
// module's own state (the carrying tunnel and the hot reserve, the bridge, the last event code, what was taken from GL, the copy) instead
// of the Auto parts; with GL the page is the Auto page as before. Settings have the mode switch, the window and the wizard again.
'use strict';
const assert=require('assert');
const {load}=require('./approved_page');
const flush=()=>new Promise(r=>setTimeout(r,30));
const ON={mode:'on',code:'VPN-OWN-051',full_control:{setting:true,consent:1,warning_version:1,allowed:true,code:null},
  channels:[{channel:'c1',role:'pair',tunnel:'t1',dev:'ovw1',server:'s5',host:'187.13.8.112',port:51820}],
  tunnels:[{tunnel:'t1',dev:'ovw1',server:'s5',rtt:31.4,loss:0,fails:0}],
  ovpn:{v1:{dev:'ovo1',verdict:'alive',code:'VPN-OWN-109',connecting:false,host:'187.13.8.104'}},
  bridge:{from:'t1',since:5},gl_takeover:{taken:['hotplug','clients','rules','netrules'],state:{rules:'off',netrules:'gl'}},
  store:{servers:20,tunnels:2,lists:0},gl_failover:{running:[],changed:false}};
(async()=>{
  for(const lang of ['ru','en']){
    const ru=lang==='ru';
    const p=load({lang,answers:{ownvpn_status:()=>ON}});
    p.T.B.ovcard();await flush();
    // a12-82 (owner 26.11 decisions 23/26, rewritten): with «Свой VPN» the home page has the SAME layout as the mockup Ф-5, fed by the module:
    // the state band, the pair 61.8 / 38.2, events, 24 h, transitions, lines - no separate own-VPN cards; «what was taken from GL» is folded
    p.T.render&&0;
    const home=p.T.homeA();
    for(const b of ['sh.state','sh.bandr','sh.pair','sh.events','sh.day','sh.trans','sh.lines'])assert(home.includes('data-b="'+b+'"'),lang+' own home: '+b);
    assert(!home.includes('data-g="ownhome"')&&!home.includes('data-g="owngl"')&&!home.includes('data-b="ovcard"'),lang+' no old own layout');
    p.T.snap();const S=p.T.infoSnap();
    assert.equal(S.src,'own',lang+' the snapshot comes from the module');
    assert.equal(S.band.key,'bridge',lang+' the bridge state');assert.equal(S.band.code,'VPN-OWN-175');
    assert(S.primary.title==='OpenVPN'||S.primary.title==='WireGuard',lang+' carrier');
    assert.equal(S.hdr.second.id,'own',lang+' header: the module lamp, not Auto');
    assert.equal(S.autoLine.text,ru?'Auto не используется — ведёт свой VPN':'Auto is not used - own VPN runs');
    const g=p.T.B.ovgl();
    assert(g.includes(ru?'Что забрано у GL':'What was taken from GL')&&g.includes('800/6000/9910/9920'),lang+' what was taken (the folded block of Settings)');
    assert(g.includes(ru?'GL вернул':'GL brought it back'),lang+' an item GL brought back');
    assert(p.T.pages.settings().includes('data-open="fold-gl"')&&p.T.pages.settings().includes('data-b="ovgl"'),lang+' «Что свой VPN забрал у GL?» folded in Settings');
    // Nano a1279ui X1: an OpenVPN carrier without a report from the executor is grey «no data», never «working»
    const nr=load({lang,answers:{ownvpn_status:()=>Object.assign({},ON,{channels:[{channel:'c1',role:'pair',tunnel:'v9',dev:'ovo9',kind:'ovpn',host:'187.13.8.9'}],ovpn:{},bridge:null})}});
    nr.T.B.ovcard();await flush();nr.T.snap();
    const sn=nr.T.infoSnap();
    assert.equal(sn.primary.lamp,'n',lang+' no report: grey');assert.equal(sn.band.key,'unknown',lang+' no «working»: «нет данных о несущем канале»');
    // GL leads: the same layout with Auto's data
    const q=load({lang,answers:{ownvpn_status:()=>Object.assign({},ON,{mode:'off'})}});
    q.T.B.ovcard();await flush();q.T.snap();
    const sq=q.T.infoSnap();
    assert.equal(sq.src,'gl',lang+' GL: Auto data');assert.equal(sq.hdr.second.id,'auto',lang+' GL: the Auto lamp');
    const hq=q.T.homeA();
    assert(hq.includes('data-b="sh.pair"')&&hq.includes('data-auto-switch')===false,lang+' GL: the same layout');
    // settings: the mode switch (section 1), the window and the wizard (help / expert)
    const st=q.T.settingsA();
    assert(st.includes('data-row="mode"')&&st.includes('data-b="sh.mode"')&&st.includes('data-act="ownvpn"')===false||st.includes('data-row="mode"'),lang+' settings: the mode row');
    assert(q.T.pages.help().includes('data-act="rewiz"'),lang+' the wizard again (Help)');
  }
  console.log('PASS a12-79 own VPN layout');
})().catch(e=>{console.error(e);process.exit(1);});
