// a12-79 (owner 25.11.2026 13:16-13:19): «данные брались из единого источника и отображались на страницах»; «в меню нет настройки ...
// чтобы это всё было едино для разных видов дизайна, и настройки брались из единого модуля». With «Свой VPN» the console tabs Channels /
// Servers / Journal and the header «Интернет» lamp read the module's ownvpn_status (never the empty Auto data); the console has the
// «Настройки» tab with the SAME settingsA() as the simple design.
'use strict';
const assert=require('assert');
const {load}=require('./approved_page');
const flush=()=>new Promise(r=>setTimeout(r,30));
const ON={mode:'on',code:'VPN-OWN-015',clock:1000,full_control:{setting:true,consent:1,warning_version:1,allowed:true,code:null},
  channels:[{channel:'c1',role:'pair',tunnel:'t1',dev:'ovw1',server:'s5',host:'187.13.8.112',port:51820}],
  tunnels:[{tunnel:'t1',dev:'ovw1',server:'s5',rtt:31,loss:0,fails:0}],
  ovpn:{v1:{dev:'ovo1',verdict:'alive',connecting:false,host:'187.13.8.104'}},
  servers:[{id:'s5',host:'187.13.8.112',country:'de',tunnel:'t1',usable:true},{id:'s6',host:'187.13.8.113',country:'de',tunnel:'t1',usable:true}],
  warm:{s6:{state:'dead',ago:30,fresh:true,host:'187.13.8.113',country:'de',tunnel:'t1'}},ctl:{rank:{s5:[4,0,2.1],s6:[1,3,9.4]}},blocked:{s6:1200},
  events:[[900,'VPN-OWN-020','kind=server'],[950,'VPN-OWN-175','channel=c1 to=v1 from=t1'],[980,'VPN-OWN-034','channel=c1 to=t1 bridge=back']]};
(async()=>{
  for(const lang of ['ru','en']){
    const ru=lang==='ru';
    const p=load({lang,answers:{ownvpn_status:()=>ON}});
    p.T.B.ovcard();await flush();
    // a12-82 (owner 26.11 decisions 22/26, rewritten): the 8 tabs became the menu of 5; every page reads the ONE snapshot of the module
    p.T.snap();const S=p.T.infoSnap();
    assert.equal(S.src,'own',lang+' own mode: the snapshot of the module');
    assert(p.T.pages.home().includes('data-b="sh.pair"')&&p.T.pages.log().includes('data-b="sh.events.d"'),lang+' home and log read the snapshot');
    // a12-83 (owner 26.11 decision 30): «Серверы и линии» = Настройки › Свой VPN › Серверы и линии, the mockup page mounted from ovservers<N>.js
    assert(p.T.pages.servers().includes('data-svhost="srv"'),lang+' servers: the mockup page inside the settings');
    assert(S.primary.title==='WireGuard'&&S.primary.host==='187.13.8.112',lang+' channels: carrier');
    assert(S.events.some(e=>e.code==='VPN-OWN-034')&&S.events.some(e=>e.code==='VPN-OWN-175'),lang+' journal: the switches');
    const wg=S.servers.wg.map(x=>x.id+':'+x.state);
    assert.deepEqual(wg,['s5:work','s6:pause'],lang+' servers from the module, working first');
    // GL leads: the Auto data
    const q=load({lang,answers:{ownvpn_status:()=>Object.assign({},ON,{mode:'off'})}});
    q.T.B.ovcard();await flush();q.T.snap();
    assert.equal(q.T.infoSnap().src,'gl',lang+' GL: the Auto data');
    // an empty Lua list ({}) never breaks the views
    const e=load({lang,answers:{ownvpn_status:()=>Object.assign({},ON,{servers:{},events:{},channels:{}})}});
    e.T.B.ovcard();await flush();
    e.T.snap();const es=e.T.infoSnap();assert(Array.isArray(es.events)&&es.servers&&Array.isArray(es.servers.wg),lang+' {} lists tolerated');
  }
  console.log('PASS a12-79 one source: own tabs + the settings tab');
})().catch(e=>{console.error(e);process.exit(1);});
