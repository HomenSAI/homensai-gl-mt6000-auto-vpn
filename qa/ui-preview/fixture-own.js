// OFFLINE SYNTHETIC FIXTURE (a12-82, owner 26.11.2026 decisions 22-27): the own VPN module's status (RPC ownvpn_status) for the loopback
// preview. Loaded before fixture-pair.js and stub.js. Nothing here is real router data: documentation addresses only (192.0.2.0/24,
// 198.51.100.0/24, 203.0.113.0/24), fictitious server names. Scenario: ?sc=own (the DEFAULT: a complete own-VPN router) | bridge | alldead |
// holdwait | glhold | noanswer | gl | first. The scenario bar of the preview lives OUTSIDE the page (#fixture-banner), never inside #app.
(function(){
const q=new URLSearchParams(location.search);
const SC=['own','lanes8','bridge','alldead','holdwait','glhold','noanswer','gl','first'];
const sc=SC.indexOf(q.get('sc'))>=0?q.get('sc'):(q.get('own')||q.get('fixture')||q.get('onboarding')?'legacy':'own');
window.HV_SCN=sc;
// a12-83 preview only: ?svdlg=add|upload|del|line|lane|hold|srvlines opens that window of «Серверы и линии» (the screenshots of every dialog)
const DLG={add:{a:'add',d:{p:'wg'}},upload:{a:'upload',d:{p:'wg'}},del:{a:'del',d:{id:'s2'}},line:{a:'line',d:{l:'c1',p:'wg'}},lane:{a:'redit',d:{l:'c2'}},hold:{a:'hold',d:{l:'c1'}},srvlines:{a:'srvlines',d:{id:'s2'}}};
if(DLG[q.get('svdlg')])window.HV_SVDLG=DLG[q.get('svdlg')];
// preview only: ?view=f5|f1 &theme=light|dark &lang=ru|en preset this browser's choices (the screenshots), ?open=all opens the folded blocks
try{const ls=window.localStorage;if(['f5','f1'].includes(q.get('view')))ls.setItem('homensai-vpn-view',q.get('view'));if(['light','dark','system'].includes(q.get('theme')))ls.setItem('homensai-vpn-theme',q.get('theme'));if(['ru','en'].includes(q.get('lang')))ls.setItem('homensai-vpn-language',q.get('lang'));}catch(e){}
if(q.get('open')==='all')setTimeout(()=>{document.querySelectorAll('details.shfold').forEach(d=>{if(!d.open){d.open=true;d.dispatchEvent(new Event('toggle'));}});},2500);
// the GL + Auto side of every scenario is the complete Auto pair of fixture-pair.js (fixture=pair implied)
if(sc!=='legacy'&&sc!=='first')window.HV_PAIR_DEFAULT=true;
const NAMES={own:['Наш VPN: всё работает','Our VPN: all works'],lanes8:['Пара и 8 полос','The pair and 8 lanes'],bridge:['Мост: трафик на OpenVPN','Bridge: traffic on OpenVPN'],alldead:['Все серверы мертвы (защита держит)','All servers dead (the protection holds)'],
  holdwait:['Держать страну: ждём сервер страны','Hold the country: waiting for a server of the country'],glhold:['Возврат к GL: ждём VPN GL (блокировка держится)','Back to GL: waiting for GL VPN (the block holds)'],
  noanswer:['Нет ответа роутера','No answer from the router'],gl:['Режим GL + Авто','GL + Auto mode'],first:['Первый запуск (мастер)','First run (wizard)']};
window.HV_SCN_NAMES=NAMES;
const CLOCK=24523.1,now=Date.now()/1000,boot=now-CLOCK;
const WG=['de1459','de1460','de1311','de1502','de1288','de1377','nl912','nl845','pl201','se330'],OV=['de1552','de1553','de1610','de1401','nl760','nl781','pl150','se411','ch220','at101'];
const wgC=['de','de','de','de','de','de','nl','nl','pl','se'],ovC=['de','de','de','de','nl','nl','pl','se','ch','at'];
function servers(){return WG.map((n,i)=>({id:'s'+(i+1),name:n+'.nordvpn.com',host:'198.51.100.'+(11+i),country:wgC[i],usable:i!==9,tunnel:'t1'}));}
function hosts(){return OV.map((n,i)=>({id:'h'+(i+1),entry:'v1',name:n+'.nordvpn.com',host:'192.0.2.'+(11+i),country:ovC[i],enabled:i!==9}));}
function ev(age,code,f){return [CLOCK-age,code,f||''];}
function trans(){
  const r=(k,ds,ago,b)=>({k,ds,ch:'c1',w:Math.round(now-ago),...(b?{b:1}:{})});
  return {kinds:[{kind:'server-change',n:9,avg_ds:94,max_ds:129,last_ds:81,last_wall:Math.round(now-3600)},{kind:'bridge-start',n:11,avg_ds:66,max_ds:100,last_ds:66,last_wall:Math.round(now-480)},
    {kind:'bridge-back',n:10,avg_ds:0,max_ds:8,last_ds:0,last_wall:Math.round(now-300)}],
    recent:[r('bridge-back',0,300,1),r('bridge-start',66,480),r('server-change',81,3600)],total:30};
}
function base(){
  return {code:'VPN-OWN-051',mode:'on',fw:'nft',wan:'up',bridge:null,clock:CLOCK,
    channels:[{channel:'c1',role:'pair',tunnel:'t1',dev:'ovw1',server:'s1',host:'198.51.100.11',port:51820},
      {channel:'c2',role:'lane',tunnel:'t2',dev:'ovw2',server:'s7',host:'198.51.100.17',port:51820},{channel:'c3',role:'lane',tunnel:'v2',dev:'ovo2',kind:'ovpn',server:null,host:'192.0.2.12'}],
    tunnels:[{tunnel:'t1',dev:'ovw1',server:'s1',cost:0,loss:0,rtt:22,fails:0,ok_since:CLOCK-3000,provider:'nordvpn'},{tunnel:'t2',dev:'ovw2',server:'s7',cost:0,loss:0,rtt:31,fails:0,ok_since:CLOCK-2000,provider:'nordvpn'}],
    ovpn:{v1:{dev:'ovo1',verdict:'alive',code:'VPN-OWN-109',connecting:false,host:'192.0.2.11'},v2:{dev:'ovo2',verdict:'alive',code:'VPN-OWN-109',connecting:false,host:'192.0.2.12'},held:{'192.0.2.14':[CLOCK+900,'VPN-OWN-110']}},
    lanes:[{channel:'c2',set:'youtube',name:'YouTube',enabled:true,tunnel:'t2',dev:'ovw2',server:'s7',country:'nl',home:['nl'],character:'normal'},
      {channel:'c3',set:'bank',name:'Банк',enabled:true,tunnel:'v2',dev:'ovo2',server:null,country:'de',home:['de'],character:'stable'}],
    holds:[{channel:'c1',role:'pair',on:true,country:'de',leave:false,after:30},{channel:'c2',role:'lane',on:false,country:null,leave:false,after:null},{channel:'c3',role:'lane',on:true,country:'de',leave:false,after:30}],
    servers:servers(),hosts:hosts(),blocked:{s5:CLOCK+600},strikes:{},ctl:{},
    warm:{s2:{state:'alive',ago:40,fresh:true},s3:{state:'alive',ago:60,fresh:true},s4:{state:'dead',ago:120,fresh:true},s6:{state:'alive',ago:30,fresh:true},s8:{state:'alive',ago:90,fresh:true}},
    settings:{warm:'on',server_first:'on',warm_every:240,warm_fresh:300,warm_best:2,first_total:0,bridge:'on',hold_gl:false,direct_ifaces:[],
      fails_needed:2,bridge_confirm:60,bridge_flap:2,bridge_flap_window:600,bridge_budget:3,bridge_window:3600,bridge_stable:300,walk_fresh:120,outage_max:180,
      ovpn_login_gap:120,ovpn_login_pace:6,ovpn_auth_pause:300,ovpn_unclean_pause:60,ovpn_fail_hold:180,ovpn_later_round:0,ovpn_session_gap:0,ovpn_sessions_default:2,ovpn_probe:true,ovpn_probe_fresh:600,ovpn_probe_every:60,autopool:0,autopool_max:10,autopool_every:86400,net_mode:{},
      probe_need:1,q_fail_loss:40,q_fail_rtt:1000,q_rec_loss:10,q_rec_rtt:500,q_min:10,q_switch:0,q_hold:60,ovpn_walk_cap:0,tput_rate:0,tput_every:900,tput_bytes:262144,  // a12-110 analogs (ov_main PAGE_NUM)
      tput_timeout:15,signal_max:2,tg_max_hour:6,test:'on',test_window:6,test_batch:4,
      glog:1,glog_flash:1,glog_flash_mb:16,glog_usb_mb:1024,glog_flash_hours:2,glog_flash_hours_nostick:24,glog_usb_days:10,net_min_s:10,flash_rated_cycles:30000,shadow:1,shadow_days:7,
      provider_failover:1,provider_return_after:120,provider_bridge:1,provider_bridge_after:180,reserve_plan:1,reserve_keep:0,gl_ui:1,online_carrier:5,online_reserve:15,online_sweep:30,online_fresh:120,online_strict:0},  // a13-137 stage 5: the readiness map (py/ov_online SETTINGS)
  // a12-111 glog / wear
    hold:null,
    // a12-107: the LAN-side networks of GL and their paths (the module's status.nets)
    nets:[{name:'lan',dev:'br-lan',zone:'lan',off:false,mode:'vpn',fixed:true},{name:'guest',dev:'br-guest',zone:'guest',off:false,mode:'vpn',fixed:false},
      {name:'iot',dev:'br-iot',zone:'iot',off:true,mode:'vpn',fixed:false}],
    events:[ev(4200,'VPN-OWN-133','version=2.1.0-alpha12-82'),ev(4100,'VPN-OWN-051','reason=owner'),ev(3700,'VPN-OWN-054','tunnel=t1 server=s4'),ev(3600,'VPN-OWN-012','tunnel=t1 from=s4 to=s1'),
      ev(3600,'VPN-OWN-203','kind=server-change channel=c1 seconds=8.1'),ev(500,'VPN-OWN-175','phase=COMMITTED from=t1 to=v1'),ev(480,'VPN-OWN-203','kind=bridge-start channel=c1 seconds=6.6'),
      ev(300,'VPN-OWN-034','phase=COMMITTED channel=c1 to=t1'),ev(300,'VPN-OWN-203','kind=bridge-back channel=c1 seconds=0.0 bridge=1')],
    transitions:trans(),
    full_control:{setting:true,consent:1,warning_version:1,allowed:true,code:null},gl_failover:{running:[],changed:false},
    gl_takeover:{taken:['hotplug','auto','clients','rules','rtp','marker','netrules'],state:{},healed:{},failed:[]},store:{servers:20,tunnels:3,lists:2},edit_rev:7};
}
// a12-107 (owner 29.11 12:42): ?sc=lanes8 = the pair + 8 lanes for the lanes card of «Главная» (5 carry, 1 switching, 1 all dead, 1 off),
// in a mixed source order on purpose (the card puts the working lanes first). Synthetic: documentation addresses, fictitious names.
function lanes8(s){
  const L=[['c4','work','Работа (Польша)','pl','t4',24,0,3000,7,2,6],['c5','torrent','Торренты','ch','t5',null,null,null,0,4,5],['c6','ua','Украина','ua','t6',null,100,null,15,1,4],
    ['c7','stream','Стриминг США','us','t7',112,2,18000,48,0,6],['c8','nl','Резерв Нидерланды','nl','t8',null,null,null,9,2,4],['c9','games','Игры','se','t9',38,0,2820,23,11,5]];
  let k=200;const srv=[];
  L.forEach(([ch,set,name,cc,tid,rtt,loss,ok,dom,net,n])=>{for(let i=0;i<n;i++)srv.push({id:'x'+(k++),name:cc+(400+i)+'.example-vpn.test',host:'203.0.113.'+(k%250),country:cc,usable:true,tunnel:tid});});
  s.servers=s.servers.concat(srv).map(x=>x.id==='s7'||x.id==='s8'?Object.assign({},x,{tunnel:'t2'}):x);
  s.hosts=s.hosts.concat([0,1,2].map(i=>({id:'hb'+i,entry:'v2',name:'de'+(1700+i)+'.example-vpn.test',host:i?'192.0.2.'+(40+i):'192.0.2.12',country:'de',enabled:true})));
  const first=tid=>srv.filter(x=>x.tunnel===tid)[0].id;
  L.forEach(([ch,set,name,cc,tid,rtt,loss,ok,dom,net])=>{
    s.channels.push({channel:ch,role:'lane',tunnel:tid,dev:'ov'+tid,server:first(tid),host:'203.0.113.1',port:51820});
    s.lanes.push({channel:ch,set:set,name:name,enabled:set!=='nl',tunnel:tid,dev:'ov'+tid,server:first(tid),country:cc,home:[cc],character:'normal',domains:dom,nets:net,refused:0});
    if(set!=='nl')s.tunnels.push({tunnel:tid,dev:'ov'+tid,server:first(tid),cost:0,loss:loss==null?0:loss,rtt:rtt,fails:set==='ua'?6:set==='torrent'?2:0,ok_since:ok==null?null:CLOCK-ok});});
  // warm checks: the Torrents lane still has live spares (it is switching), every server of the Ukraine lane is dead (the lane is blocked)
  srv.forEach(x=>{if(x.tunnel==='t5')s.warm[x.id]={state:'alive',ago:30,fresh:true};if(x.tunnel==='t6')s.warm[x.id]={state:'dead',ago:20,fresh:true};});
  s.pending={t5:['server',srv.filter(x=>x.tunnel==='t5')[2].id,CLOCK-24,0,1,false]};
  s.lanes[0].domains=48;s.lanes[0].nets=0;s.lanes[1].domains=12;s.lanes[1].nets=3;
  s.events.push(ev(720,'VPN-OWN-073','channel=c6 tunnel=t6 tried=4'),ev(30,'VPN-OWN-062','tunnel=t5 server=x207'),ev(24,'VPN-OWN-012','tunnel=t5 from=x207 to=x208'),ev(5000,'VPN-OWN-191','lane=c8 on=0'));
  return s;
}
window.fixtureLanes8=function(){const s=base();return lanes8(s);};
window.fixtureOwn=function(){
  if(sc==='legacy')return null;
  if(sc==='noanswer')return 'reject';
  if(sc==='gl'||sc==='first')return {code:'VPN-OWN-129',mode:'off',clock:CLOCK,full_control:{setting:false,consent:0,warning_version:1,allowed:true,code:null},settings:{bridge:'on',hold_gl:true,direct_ifaces:[]},events:[],servers:servers(),hosts:hosts(),transitions:{kinds:[],recent:[],total:0}};
  const s=base();
  if(sc==='lanes8')return lanes8(s);
  if(sc==='bridge'){s.bridge={from:'t1',since:CLOCK-40};s.code='VPN-OWN-175';s.channels[0]=Object.assign({},s.channels[0],{tunnel:'v1',dev:'ovo1',kind:'ovpn',server:null,host:'192.0.2.11'});
    s.tunnels[0]=Object.assign({},s.tunnels[0],{fails:3,rtt:null,loss:100});s.events.push(ev(40,'VPN-OWN-054','tunnel=t1 server=s1'),ev(39,'VPN-OWN-175','phase=COMMITTED from=t1 to=v1'),ev(20,'VPN-OWN-012','tunnel=t1 from=s1 to=s2'));}
  if(sc==='alldead'){s.code='VPN-OWN-055';s.tunnels[0]=Object.assign({},s.tunnels[0],{fails:5,rtt:null,loss:100});s.ovpn.v1=Object.assign({},s.ovpn.v1,{verdict:'dead',code:'VPN-OWN-126'});
    Object.keys(s.warm).forEach(k=>{s.warm[k]={state:'dead',ago:20,fresh:true};});s.events.push(ev(120,'VPN-OWN-159','channel=c1 tried=10'),ev(100,'VPN-OWN-126','member=v1'),ev(90,'VPN-OWN-055','killswitch=1'));}
  if(sc==='holdwait'){s.code='VPN-OWN-194';s.tunnels[0]=Object.assign({},s.tunnels[0],{fails:4,rtt:null,loss:100});s.ovpn.v1=Object.assign({},s.ovpn.v1,{verdict:'dead',code:'VPN-OWN-126'});
    s.ctl={hold:{c1:{cc:'de',since:CLOCK-180,pz:0}}};s.events.push(ev(200,'VPN-OWN-159','channel=c1 tried=6'),ev(180,'VPN-OWN-194','channel=c1 country=de'));}
  if(sc==='glhold'){s.mode='restoring';s.code='VPN-OWN-232';s.settings.hold_gl=true;s.hold={since:Math.round(now-75),reason:'owner',devs:['wgclient1'],miss:'wgclient1:answer'};
    s.channels=[];s.tunnels=[];s.lanes=[];s.events.push(ev(80,'VPN-OWN-163','reason=owner'),ev(75,'VPN-OWN-229','devs=wgclient1'),ev(30,'VPN-OWN-232','miss=wgclient1:answer'));}
  return s;
};
// the scenario bar (outside the product page): one link per scenario
window.fixtureBar=function(host){
  if(sc==='legacy'||!host)return;
  const lang=q.get('lang')==='en'?1:0;host.textContent='';
  host.append(document.createTextNode((lang?'PREVIEW · synthetic data, not a router · scenario: ':'ПРОСМОТР · учебные данные, не роутер · сценарий: ')));
  SC.forEach(k=>{const a=document.createElement('a');const u=new URLSearchParams(location.search);u.set('sc',k);if(k==='first')u.set('wizard','1');else u.delete('wizard');a.href='?'+u.toString();a.textContent=NAMES[k][lang];if(k===sc)a.setAttribute('aria-current','true');host.append(a,document.createTextNode(' · '));});
};
})();
