window.E=function(tag,attrs,children){if(Array.isArray(tag)){let f=document.createDocumentFragment();tag.forEach(n=>f.append(n));return f;}let n=document.createElement(tag);Object.entries(attrs||{}).forEach(([k,v])=>{if(v==null)return;if(typeof v==='function')n.addEventListener(k,v);else if(v===true)n.setAttribute(k,'');else if(v!==false)n.setAttribute(k,v);});function add(c){if(c==null)return;if(Array.isArray(c))c.forEach(add);else n.append(c instanceof Node?c:document.createTextNode(String(c)));}add(children);return n;};
const asset='/router/files/www/luci-static/resources/view/homensai-vpn/';
const lazyAsset='/router/files/www/luci-static/resources/';
window.L={resource:x=>x.indexOf('view/homensai-vpn/')===0?asset+x.replace('view/homensai-vpn/',''):lazyAsset+x,url:()=>'/qa/ui-preview/index.html',
 // Optional modules (help<N>.js, pick<N>.js): the LuCI class contract, evaluated from the same served files.
 require:name=>fetch(lazyAsset+name.replace(/\./g,'/')+'.js',{cache:'no-store'}).then(r=>{if(!r.ok)throw new Error('PREVIEW-LAZY-MISSING');return r.text();}).then(s=>new Function('window','document','L','baseclass',s)(window,document,window.L,window.baseclass).instantiate([]))};
window.baseclass={extend:o=>({instantiate:()=>o})};
window.request={get:url=>fetch(url,{cache:'no-store'}).then(r=>r.text().then(t=>({ok:r.ok,text:()=>t})))};window.view={extend:x=>x};
window.poll={add:fn=>{window.fixturePoll=fn;}};
window.ui={showModal:(title,children)=>{ui.hideModal();document.body.appendChild(E('section',{id:'qa-modal',role:'dialog','aria-label':title},[E('h2',{},title),children]));},hideModal:()=>{document.getElementById('qa-modal')?.remove();},addNotification:(_,node)=>{document.querySelector('.qa-notice')?.remove();document.body.appendChild(E('aside',{class:'qa-notice',role:'status'},node));}};
const now=Date.now()/1000,day=new Intl.DateTimeFormat('sv-SE',{timeZone:'Europe/Berlin',year:'numeric',month:'2-digit',day:'2-digit'}).format(new Date());
const profiles=[['a','de1459.nordvpn.com.udp_2.6','openvpn','Main',null],['b','ua68.nordvpn.com.tcp_2.6','openvpn','Main',null],['c','nl-ams-wg-12','wireguard','Backup','CHECK-001'],['d','Poland Warsaw','openvpn','Backup','DNS-001']].map(([id,name,protocol,channel,code])=>({id,name,router_name:name,protocol,channel,interface:'vpn'+id,time:now,code,dns_ok:!code,https_success:code?0:2,rtt_ms:20+id.charCodeAt(0),exit_ip:code?undefined:'203.0.113.'+id.charCodeAt(0)}));
const lampMode=new URLSearchParams(location.search).get('lamp');if(lampMode==='inactive')profiles[1].interface=null;if(lampMode==='stale')profiles[1].time=now-120;
if(new URLSearchParams(location.search).get('stress')==='400'){for(let i=profiles.length;i<400;i++)profiles.push({id:'stress'+i,name:('Long synthetic server '+i+' — ').repeat(12),channel:'Synthetic long channel '+i,protocol:i%2?'wireguard':'openvpn',interface:null,time:now,code:'INACTIVE'});}
const servers=profiles.map((p,i)=>({profile:p.id,name:p.name,channel:p.channel,priority:i+1,enabled:true}));
const settings={terms_version:(new URLSearchParams(location.search).get('terms')==='gate'?'':'1'),setup_complete:true,onboarding_complete:true,onboarding_version:1,native_session_loss_fixture:true,enabled:true,plan_source:'a',plan_target:'b',interval:30,checkpoint:900,probe_limit:16,native_duration:10,native_session_loss:false,telegram_configured:true,telegram_destination:'@example_channel',telegram_enabled:false,telegram_schedule:'daily',telegram_hour:7,telegram_interval:60,telegram_weekly:true,telegram_monthly:true};
const spare=Array.from({length:8},(_,i)=>({id:'spare'+i,name:'offline-'+i,protocol:'openvpn',interface:null}));const inventory={profiles:profiles.concat(spare),servers,settings};
const status={time:now,profiles,samples:Array.from({length:40},(_,i)=>({id:i%2?'a':'b',time:now-(40-i)*30,code:null,dns_ok:true,https_success:2,rtt_ms:(i%2?38+((i*7)%13):72+((i*11)%29))})),...(new URLSearchParams(location.search).get('readiness')==='ok'?{system_readiness:{time:now,board:{model:'GL.iNet GL-MT6000',board_name:'glinet,gl-mt6000',firmware:'4.11.0'},checks:[['PYTHON-39-MINIMUM','pass'],['DEPENDENCY-UBUS','pass'],['DEPENDENCY-UCI','pass'],['DEPENDENCY-LUA','pass'],['DEPENDENCY-IP','pass'],['RPC-PLUGIN','pass'],['CA-BUNDLE','fail'],['CONFIG-STORAGE-FREE','pass']].map(([code,state])=>({code,state}))}}:{}),native_failover:{state:'COMMITTED',source:'a',target:'b',time:now},auto_control:{requested:'on',requested_at:now-10,control_revision:'00000000000000000000000000000001'},failover_plan:{state:'SWITCH-RECOMMENDED',source:'a',target:'b',applied:false,blockers:['GL-ADAPTER-UNVERIFIED','WORKER-COORDINATION-UNVERIFIED','LAN-PATH-UNVERIFIED','DNS-POLICY-UNVERIFIED','KILLSWITCH-UNVERIFIED','IPV6-POLICY-UNVERIFIED','WATCHDOG-UNVERIFIED','SCOPED-CONNTRACK-UNVERIFIED'],recommendation:{target:'b'}},accounting:{months:{[day.slice(0,7)]:{rx:1e9,tx:2e9,seconds:3600}},days:Object.assign({[day]:{rx:1e9,tx:2e9,seconds:3600,observed:true}},Object.fromEntries(Array.from({length:12},(_,k)=>{const d=new Date(Date.now()-(k+1)*86400000).toISOString().slice(0,10);return [d,k===4?{rx:0,tx:0,seconds:0,observed:false}:{rx:(0.4+((k*37)%9)/10)*1e9,tx:(0.2+((k*53)%7)/12)*1e9,seconds:86400,observed:true}];}))),activity:Object.fromEntries(profiles.map(p=>[p.id,{name:p.name,protocol:p.protocol,days:{[day]:{up:2880,down:720,unknown:0,connections:2,failures:1}}}]))},events:[{time:now-60,code:'DNS-001',profile:'d'}],native_history:{available:true,timezone:'Europe/Berlin',events:[{sequence:1,time:now-30,state:'APPLYING',source:'a',target:'b',transition_kind:'server',codes:['OFFLINE-FIXTURE'],trial:false},{sequence:2,time:now-28,state:'WAIT-CLIENT',source:'a',target:'b',codes:[],trial:false},{sequence:3,time:now-25,state:'COMMITTED',source:'a',target:'b',codes:[],trial:false},{sequence:4,time:now-20,state:'APPLYING',source:'b',target:'d',transition_kind:'channel',codes:['OFFLINE-FIXTURE'],trial:false},{sequence:5,time:now-12,state:'ROLLED-BACK',source:'b',target:'d',codes:['DNS-001'],trial:false}],months:{}},speed_tests:{results:[{id:'a',time:now,download:{mbps:30},upload:{mbps:10}},{id:'b',time:now,download:{mbps:50},upload:{mbps:20}}]}};
if(new URLSearchParams(location.search).get('source')==='failed'){profiles[0].code='DNS-001';profiles[0].dns_ok=false;profiles[0].https_success=0;} const power=new URLSearchParams(location.search).get('power');if(power==='off'){status.native_failover.state='STOPPED';status.auto_control.requested='off';}if(power==='primary'){status.native_failover.state='OBSERVING';status.native_failover.certified=true;}if(power==='restoring')status.native_failover.state='RESTORING';if(power==='pending')status.native_failover.state='APPLYING';if(power==='error')status.native_failover.state='DEGRADED-ON-RESERVE';
// A dedicated loopback harness supplies a RAM-only synthetic backend across document/browser-storage resets.
const onboardingFixture=['first','defer'].includes(new URLSearchParams(location.search).get('onboarding'))||window.HV_SCN==='first'||!!window.fixtureOnboardingBackend;
if(onboardingFixture){
 Object.assign(settings,{onboarding_complete:false,onboarding_version:0,telegram_configured:false,telegram_destination:'',telegram_enabled:false,plan_enabled:false});
 Object.assign(status.native_failover,{state:'STOPPED'});status.auto_control.requested='off';
 if(window.fixtureOnboardingSaved){Object.assign(settings,window.fixtureOnboardingSaved.settings);inventory.servers=window.fixtureOnboardingSaved.servers;}
 if(new URLSearchParams(location.search).get('profiles')==='none'){inventory.profiles=[];inventory.servers=[];settings.plan_source='';settings.plan_target='';}
}
function fixtureOnboardingSave(args){
 function commit(){
  if(!window.fixtureOnboardingBackend)return Promise.resolve({saved:false,code:'SYNTHETIC-BACKEND-UNAVAILABLE'});
  return fetch(window.fixtureOnboardingBackend,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(args)}).then(response=>{if(!response.ok)throw Error('SYNTHETIC-BACKEND-FAILED');return response.json();});
 }
 if(window.fixtureOnboardingSaveMode==='pending')return new Promise((resolve,reject)=>{window.fixturePending={resolve:()=>commit().then(resolve,reject),reject};});
 return commit();
}
// «Серверы и линии» (a12-81): a synthetic backend of private/ownvpn/ui-servers-mockup/API-CONTRACT.ru.md v1 (documentation addresses only).
// ?own=on&srv=ok | empty (lists as {}) | absent (an older backend) | conflict | lost | refuse | busy | xss | off
window.fixtureServers=(function(){
 const mode=new URLSearchParams(location.search).get('srv')||'';
 let rev=7,next=40,once=0;const rids={};
 const S=(id,name,host,country,state,ping,rank,extra)=>Object.assign({id,proto:'wg',name,host,host_name:null,port:51820,transport:'udp',country,country_by:country?'gl':null,account:'i1',psk:false,origin:'gl',enabled:true,pin:false,usable:true,code:null,leaving:null,state,pause_left:null,checked_ago:120,n:null,lines:[],carries:[],reserves:[],answers:rank?rank[0]:null,failures:rank?rank[1]:null,first_answer_s:rank?rank[2]:null,ping_ms:ping,ping_ago:ping==null?null:95},extra||{});
 const O=(id,name,host,country,state,ping,rank,extra)=>{const x=S(id,name,host,country,state,ping,rank,extra);x.proto='ovpn';delete x.account;x.profiles=extra&&extra.profiles||['v1'];x.port=extra&&extra.port||1194;x.transport=extra&&extra.transport||'udp';return x;};
 let servers=[S('s1','de-fra-wg-001','198.51.100.11','de','carrier',31,[52,0,.31],{carries:['c3']}),S('s2','de-fra-wg-002','198.51.100.12','de','pause',44,[30,4,.55],{pause_left:360}),S('s3','de-ber-wg-003','198.51.100.23','de','carrier',28,[88,1,.27],{carries:['c1'],psk:true}),S('s4','de-ber-wg-004','198.51.100.24','de','off',95,[12,7,1.9],{enabled:false}),S('s5','de-muc-wg-005','198.51.100.35','de','alive',36,[40,2,.44]),S('s6','de-muc-wg-006','198.51.100.36','de','alive',52,[9,0,.62],{account:'i2',origin:'manual'}),
  S('s7','nl-ams-wg-007','203.0.113.17','nl','carrier',24,[61,0,.22],{carries:['c2'],account:'i2'}),S('s8','pl-waw-wg-008','203.0.113.18','pl','unknown',null,null,{account:'i2'}),S('s9','nl-rtm-wg-009','203.0.113.29','nl','dead',61,[5,9,null],{account:'i2'}),S('s10',null,'203.0.113.30',null,'alive',33,[3,0,.35],{account:'i2'}),
  O('h1','de-fra-ov-01','192.0.2.11','de','reserve',35,[20,0,.9],{reserves:['c1']}),O('h2','de-fra-ov-02','192.0.2.12','de','alive',47,[11,1,1.2],{port:443,transport:'tcp'}),O('h3','se-sto-ov-03','192.0.2.23','se','alive',58,[9,0,1.05]),O('h4','nl-ams-ov-04','192.0.2.24','nl','pause',66,[4,3,null],{pause_left:180}),O('h5','de-ber-ov-05','192.0.2.35','de','unknown',null,null),O('h9','ov-09','192.0.2.49','qx','unknown',null,null,{profiles:['v2']}),O('h7','nl-rtm-ov-07','192.0.2.47','nl','reserve',29,[15,0,.95],{reserves:['c2'],profiles:['v2']})];
 const order={wg:{mode:'fastest',mode_own:false,pin:null,ids:servers.filter(s=>s.proto==='wg').map(s=>s.id)},ovpn:{mode:'list',mode_own:true,pin:null,ids:servers.filter(s=>s.proto==='ovpn').map(s=>s.id)}};
 const M=(tunnel,proto,dev,server,countries,list)=>({tunnel,proto,dev,server,countries,all:list,dormant:false});
 const lines=[{line:'c1',role:'pair',set:null,name:null,enabled:true,order:0,hold:{on:true,country:'de',leave:true,after:30,to:['pl','nl'],state:'hold'},active:'t1',primary:'t1',end:'block',off:'pair',fallback:null,other_protocol:true,members:[M('t1','wg','ovw1','s3',['de'],['s1','s2','s3','s4','s5','s6']),M('v1','ovpn','ovo1','h1',null,['h1','h2','h3','h4','h5'])]},
  {line:'c3',role:'lane',hold:{on:true,country:'de',leave:false,after:30,state:'hold'},set:'bank',name:'Банк',enabled:true,order:1,active:'t3',primary:null,end:'block',off:'pair',fallback:{on:false,countries:null,locked:true},other_protocol:false,members:[M('t3','wg','ovw3','s1',['de'],['s1','s2'])]},
  {line:'c2',role:'lane',hold:{on:false,country:null,leave:false,after:30,state:'off'},set:'youtube',name:'YouTube',enabled:true,order:2,active:'t2',primary:null,end:'block',off:'pair',fallback:{on:true,countries:['de','pl'],locked:false},other_protocol:true,members:[M('t2','wg','ovw2','s7',['nl'],['s7','s8','s9']),M('v2','ovpn','ovo2','h7',['nl'],['h7','h9'])]},
  {line:'c5',role:'lane',hold:{on:false,country:null,leave:false,after:30,state:'off'},set:'netflix',name:'Netflix',enabled:false,order:3,active:'t5',primary:null,end:'block',off:'pair',fallback:{on:true,countries:null,locked:false},other_protocol:false,members:[M('t5','wg','ovw5',null,['nl'],['s7','s9'])]}];
 let removed=[{key:'wg:203.0.113.99:51820:fixture',proto:'wg',name:'old-wg-099',host:'203.0.113.99',port:51820}],last=null;
 if(mode==='xss'){const bad='<img src=x onerror="window.__xss=1">"\'&';servers[0].name=bad;servers[1].code=bad;servers[4].country=bad;servers[5].account=bad;lines[1].name=bad;lines[2].set=bad;lines[2].members[0].dev=bad;removed[0].name=bad;removed[0].key=bad;servers[6].id='s"7<b>';lines[2].members[0].all[0]='s"7<b>';}
 const get=()=>{
  const n={};for(const p of ['wg','ovpn'])order[p].ids.forEach((id,i)=>{n[id]=i+1;});
  const rows=servers.map(s=>{const ls=[];lines.forEach(l=>l.members.forEach(m=>{if(m.all.includes(s.id)){const ok=!m.countries||m.countries.includes(s.country);ls.push({line:l.line,tunnel:m.tunnel,walk:s.enabled&&ok,why:!s.enabled?'off':ok?null:'country'});}}));return Object.assign({},s,{pin:order[s.proto].pin===s.id,lines:ls,n:s.enabled&&ls.some(x=>x.walk)&&s.state!=='pause'?n[s.id]:null});});
  const by=id=>servers.find(s=>s.id===id);
  const out={done:true,code:null,api:1,rev,mode:mode==='off'?'off':'on',clock:24523.1,limits:{servers_per_wg:32,servers_per_ovpn:64,servers_total:256,ops:200,name:64,upload_bytes:2097152,text_bytes:48000,zip_files:100,zip_unpacked:1048576},order:JSON.parse(JSON.stringify(order)),accounts:[{id:'i1',provider:'fixture-a',address:['10.5.0.2/32'],servers:5},{id:'i2',provider:'fixture-b',address:['10.6.0.2/32'],servers:5}],profiles:[{id:'v1',dev:'ovo1',servers:5,login:true,x509:true},{id:'v2',dev:'ovo2',servers:2,login:true,x509:false}],servers:rows,
   lines:lines.map(l=>Object.assign({},l,{members:l.members.map(m=>{const inc=m.all.filter(x=>by(x)&&(!m.countries||m.countries.includes(by(x).country))),oth=m.all.filter(x=>by(x)&&!inc.includes(x));const r=Object.assign({},m,{servers:inc,other:oth,walk:inc.filter(x=>by(x).enabled&&x!==m.server&&['alive','carrier','reserve'].includes(by(x).state)),enabled_n:inc.filter(x=>by(x).enabled).length,alive_n:1});delete r.all;return r;})})),removed,last_edit:last,unsupported:['devices','dns_rework','lane_create']};
  if(mode==='empty')Object.assign(out,{servers:{},lines:{},removed:{},accounts:{},profiles:{},order:{},unsupported:{}});
  return out;};
 const edit=(base,rid,ops)=>{
  if(rids[rid])return rids[rid];
  if(mode==='busy'&&once++<2)return {done:false,code:'VPN-OWN-048',why:'busy'};
  if(mode==='conflict'&&!once++){rev++;servers.find(s=>s.id==='s6').enabled=false;servers.find(s=>s.id==='s6').state='off';order.ovpn.ids.reverse();}
  if(base!==rev)return {done:false,code:'VPN-OWN-193',why:'revision',rev,errors:[]};
  if(mode==='refuse')return {done:false,code:'VPN-OWN-193',why:'ops',rev,errors:[{i:0,field:'pub',code:'VPN-OWN-182',why:'key'}]};
  const ref={},id=x=>ref[x]||x,res=[],leaving=[],find=x=>servers.find(s=>s.id===id(x)),ln=x=>lines.find(l=>l.line===x),mem=t=>lines.flatMap(l=>l.members).find(m=>m.tunnel===t);
  ops.forEach((o,i)=>{const s=o.server?find(o.server):null;let code='VPN-OWN-170';
   if(o.op==='enable'){if(!o.on&&(s.carries.length||s.reserves.length)){s.leaving='off';leaving.push(s.id);code='VPN-OWN-179';}s.enabled=o.on;if(!o.on&&!s.leaving)s.state='off';else if(o.on&&s.state==='off')s.state='unknown';}
   else if(o.op==='remove'){if(s.carries.length||s.reserves.length){s.leaving='remove';leaving.push(s.id);code='VPN-OWN-179';}else{servers=servers.filter(x=>x!==s);order[s.proto].ids=order[s.proto].ids.filter(x=>x!==s.id);removed.push({key:s.proto+':'+s.host+':'+s.port+':fixture',proto:s.proto,name:s.name,host:s.host,port:s.port});code='VPN-OWN-178';}}
   else if(o.op==='restore')removed=removed.filter(x=>x.key!==o.key);
   else if(o.op==='edit')['name','country','host','port','transport'].forEach(k=>{if(k in o)s[k]=o[k];});
   else if(o.op==='pin')order[o.proto].pin=o.server?id(o.server):null;
   else if(o.op==='order'){order[o.proto].ids=o.ids.map(id);code='VPN-OWN-184';}
   else if(o.op==='mode'){order[o.proto].mode=o.mode;order[o.proto].mode_own=true;code='VPN-OWN-184';}
   else if(o.op==='primary')ln(o.line).primary=o.tunnel;
   else if(o.op==='add'){const n=(o.proto==='wg'?'s':'h')+(next++),f=o.from?{host:'203.0.113.5'+o.from.n,port:51820}:o;ref[o.ref]=n;servers.push((o.proto==='wg'?S:O)(n,o.name||null,f.host,o.country||'nl','unknown',null,null,{origin:o.from?'file':'manual'}));order[o.proto].ids.push(n);o.lines.forEach(t=>mem(t).all.push(n));code='VPN-OWN-177';}
   else if(o.op==='members')mem(o.tunnel).all=o.servers.map(id);
   else if(o.op==='countries')mem(o.tunnel).countries=o.countries;
   else if(o.op==='fallback')Object.assign(ln(o.line).fallback,{on:o.on,countries:o.countries});
   else if(o.op==='other_protocol')ln(o.line).other_protocol=o.on;
   else if(o.op==='lane'){ln(o.line).enabled=o.on;code='VPN-OWN-191';}
   else if(o.op==='lane_order')o.lines.forEach((x,k)=>{ln(x).order=k+1;});
   else if(o.op==='lane_name')ln(o.line).name=o.name;
   res.push({i,code,id:s?s.id:o.ref?ref[o.ref]:undefined});});
  rev++;last={code:'VPN-OWN-170',t:Math.floor(Date.now()/1000)};
  rids[rid]={done:true,code:'VPN-OWN-170',why:null,rev,results:res,leaving,notes:[]};
  if(mode==='lost'&&!once++)throw new Error('OFFLINE-LOST-ANSWER');
  return rids[rid];};
 return {calls:[],handle(params,args){const q={};(params||[]).forEach((k,i)=>{q[k]=args[i];});this.calls.push({action:q.action,base:q.base,rid:q.rid,ops:q.ops?JSON.parse(JSON.stringify(q.ops)):undefined});
  try{
   if(mode==='absent')return Promise.resolve({done:false,code:'VPN-OWN-129'});
   if(q.action==='servers_get')return Promise.resolve(JSON.parse(JSON.stringify(get())));
   if(q.action==='journal_get'){const now=Math.floor(Date.now()/1000);  // a12-119: the journal by time (synthetic)
    if(q.until)return Promise.resolve({done:true,source:'usb',period:q.period||'6h',now,since:now-21600,oldest:now-86400,rows:[[now-7200,'VPN-OWN-175','channel=c1 to=v1 from=t1 phase=COMMITTED bridge=start',1]],more_before:null});
    return Promise.resolve({done:true,source:'usb',period:q.period||'6h',now,since:now-21600,oldest:now-86400,more_before:now-3601,rows:[[now-60,'VPN-OWN-664','n=15 alive=14 dead=1 refused=0 other=0 why=bg ms=6030',40],[now-300,'VPN-OWN-203','kind=bridge-back channel=c1 seconds=66.0',1],[now-900,'VPN-OWN-684','reason=+9_-2 added=9 dead=2 gone=0 unused=0 total=40',1],[now-3600,'VPN-OWN-055','all_dead=true',1]]});}
   if(q.action==='edit')return Promise.resolve(JSON.parse(JSON.stringify(edit(q.base,q.rid,q.ops))));
   if(q.action==='parse')return Promise.resolve(/bad/.test(q.name)?{done:false,code:'VPN-OWN-183',why:'type'}:{done:true,code:'VPN-OWN-192',token:'fixture'+Math.random().toString(16).slice(2),expires:900,items:[{n:0,file:q.name,type:/ovpn$/.test(q.name)?'ovpn':'wg',result:'account',code:'VPN-OWN-177',why:null,name:q.name.replace(/\..*/,''),host:'203.0.113.51',host_name:null,port:51820,transport:'udp',country:'nl',account:'i1',account_new:false,profile:null,dup:null},{n:1,file:'copy-'+q.name,type:'wg',result:'dup',code:'VPN-OWN-181',dup:'s3'}]});
   return Promise.resolve({done:true,code:q.action==='refresh'?'VPN-OWN-173':null});
  }catch(e){return Promise.reject(e);}}};
})();
window.fixtureCalls=[];window.rpc={declare:spec=>(...args)=>{window.fixtureCalls.push({method:spec.method,params:spec.params,args:spec.method==='setup_telegram'?['<masked>',...args.slice(1)]:spec.method==='setup_onboarding'?args.map((part,index)=>index===4?{...part,token:part.token?'<masked>':''}:part):args});if(spec.method==='setup_onboarding'&&onboardingFixture)return fixtureOnboardingSave(args);if(spec.method==='scan'){if(new URLSearchParams(location.search).get('check')==='fail')return Promise.reject(new Error('OFFLINE-SCAN-FAILURE'));const stamp=Date.now()/1000,id=Math.floor(stamp*1000).toString(16).padStart(32,'0');status.scan={request_id:id,requested_at:stamp,state:'QUEUED'};setTimeout(()=>{status.scan.state='RUNNING';window.fixturePoll?.();},300);setTimeout(()=>{status.scan={...status.scan,state:'COMPLETED',finished_at:Date.now()/1000,measured_at:Date.now()/1000,measurement_request_id:id,checked:3,failed:0};window.fixturePoll?.();},1500);return Promise.resolve({...status.scan,queued:true});}if(new URLSearchParams(location.search).get('rpc')==='fail'&&spec.method.startsWith('setup_')&&spec.method!=='setup_check')return Promise.reject(new Error('OFFLINE-RPC-FAILURE'));if(new URLSearchParams(location.search).get('rpc')==='pending'&&spec.method.startsWith('setup_')&&spec.method!=='setup_check')return new Promise((resolve,reject)=>{window.fixturePending={resolve,reject};});if(spec.method==='ownvpn_state'&&args[0]==='servers')return fixtureServers.handle(['action'],['servers_get']);
if(spec.method==='ownvpn_state'&&args[0]==='journal')return fixtureServers.handle(['action','period'],['journal_get',args[1]]);
if(spec.method==='ownvpn_state'&&args[0]==='neuro')return Promise.resolve(window.fixtureNeuro());
if(spec.method==='ownvpn_state'&&!args[0]){
 const state=window.fixtureState();
 return state==='reject'?Promise.reject(new Error('OFFLINE-NO-ANSWER')):Promise.resolve(state);
}
if(window.HV_SCN==='noanswer'&&['status','inventory','ownvpn_status'].includes(spec.method))return Promise.reject(new Error('OFFLINE-NO-ANSWER'));if(spec.method==='ownvpn'&&(new URLSearchParams(location.search).get('srv')||(window.HV_SCN&&window.HV_SCN!=='legacy'&&!(args[0]==='hold_release'||String(args[0]).indexOf('set:')===0))))return window.fixtureServers.handle(spec.params,args);if(spec.method==='ownvpn'&&window.fixtureOwn&&window.fixtureOwn()){const o=window.fixtureOwn();return Promise.resolve({done:true,code:args[0]==='hold_release'?'VPN-OWN-231':'VPN-OWN-150',status:o});}if(spec.method==='ownvpn_status'&&window.fixtureOwn){const o=window.fixtureOwn();if(o==='reject')return Promise.reject(new Error('OFFLINE-NO-ANSWER'));if(o)return Promise.resolve(o);}if(spec.method==='ownvpn_status'){const own=new URLSearchParams(location.search).get('own');if(own){const fc={setting:true,consent:1,warning_version:1,allowed:true,code:null};return Promise.resolve(own==='on'||own==='bridge'?{mode:'on',code:own==='bridge'?'VPN-OWN-175':'VPN-OWN-051',full_control:fc,gl_failover:{running:[],changed:false},channels:[{channel:'c1',role:'pair',tunnel:own==='bridge'?'v1':'t1',dev:own==='bridge'?'ovo1':'ovw1',server:'s5',host:own==='bridge'?'198.51.100.21':'203.0.113.12',port:51820,kind:own==='bridge'?'ovpn':undefined}],tunnels:[{tunnel:'t1',dev:'ovw1',server:'s5',rtt:31,loss:0,fails:own==='bridge'?2:0}],ovpn:{v1:{dev:'ovo1',verdict:'alive',code:'VPN-OWN-109',connecting:false,host:'198.51.100.21'}},bridge:own==='bridge'?{from:'t1',since:1}:null,gl_takeover:{taken:['hotplug','auto','clients','rules','rtp','marker','netrules'],state:{}},store:{servers:20,tunnels:2,lists:0}}:own==='switching'?{mode:'restoring',code:'VPN-OWN-163',full_control:fc}:{mode:'off',code:'VPN-OWN-129',full_control:fc});}}return Promise.resolve(spec.method==='inventory'?inventory:spec.method==='status'?status:spec.method==='setup_check'?{passed:true}:spec.method.startsWith('setup_')?{saved:true}:spec.method==='native_start'?{accepted:false,blockers:['OFFLINE-NO-NATIVE-ADAPTER']}:{queued:true,accepted:true});}};
if(typeof window.HV_FIXTURE==='function')window.HV_FIXTURE({status,inventory,settings,profiles});
// Explicit synthetic diagnostics scenes, never inferred from a real router.
const vendorScene=new URLSearchParams(location.search).get('vendor');
if(['stable','pending','changed','unknown','stale','wan','same-tunnel'].includes(vendorScene)){
 const stamp=Date.now()/1000,changed=stamp-120;
 settings.plan_source_tunnel='openvpn:vpna';settings.plan_target_tunnel='openvpn:vpnb';
 status.capabilities={native_apply:false,reason:'SYNTHETIC-NO-VENDOR-ADAPTER'};
 status.native_failover.state='DISABLED';status.auto_control.requested='off';
 if(vendorScene==='changed'){
  const replacement={...profiles[0],id:'a2',name:'Germany replacement',router_name:'Germany replacement',interface:'vpna'};
  profiles[0].interface=null;profiles[0].code='PROFILE-INACTIVE';profiles.push(replacement);inventory.profiles.push(replacement);
 }
 profiles.forEach((p,index)=>{
  p.vendor_tunnel_id=p.interface?p.protocol+':'+p.interface:null;
  p.vendor_profile_group_id=p.protocol==='openvpn'?'openvpn:10':'wireguard:20';
  p.vendor_generation=p.interface?'abcde'[index%5].repeat(32):null;
  p.vendor_changed_at=changed;p.vendor_state=p.interface?'SETTLED':'UNKNOWN';
  p.time=stamp;
 });
 const groups=profiles.filter(p=>p.interface).map(p=>({id:p.vendor_tunnel_id,protocol:p.protocol,profile_group_id:p.vendor_profile_group_id,
  profiles:[p.id],active_profiles:[p.id],current_profile:p.id,previous_profile:null,state:'SETTLED',generation:p.vendor_generation,
  changed_at:changed,stable_samples:4,time:stamp,vendor_attempts_exhausted:null}));
 const source=groups.find(g=>g.id==='openvpn:vpna'),sourceRow=profiles.find(p=>p.id===source.current_profile);
 const coordination={version:1,time:stamp,state:'READY',code:'CROSS-TUNNEL-READY',source_tunnel:settings.plan_source_tunnel,
  target_tunnel:settings.plan_target_tunnel,transition:'channel',vendor_reason:'UNOBSERVED',can_apply:false,vendor_attempts_exhausted:null};
 const observedEvents=[];
 if(vendorScene==='pending'||vendorScene==='changed'){
  source.state='PENDING';source.stable_samples=1;source.changed_at=stamp-5;
  sourceRow.vendor_state='PENDING';sourceRow.vendor_changed_at=stamp-5;
  Object.assign(coordination,{state:'HOLD',code:'VENDOR-SETTLING',settle_until:stamp+55});
 }
 if(vendorScene==='changed'){
  source.profiles=['a','a2'];source.previous_profile='a';
  observedEvents.push({time:stamp-5,tunnel:source.id,previous_profile:'a',current_profile:'a2',code:'VENDOR-PROFILE-CHANGED',cause:'UNOBSERVED'});
 }
 if(vendorScene==='unknown'){
  Object.assign(source,{state:'UNKNOWN',generation:null,active_profiles:[],current_profile:null,stable_samples:0});
  Object.assign(sourceRow,{vendor_state:'UNKNOWN',vendor_generation:null,code:'VENDOR-IDENTITY-UNKNOWN'});
  Object.assign(coordination,{state:'UNKNOWN',code:'VENDOR-IDENTITY-UNKNOWN'});
 }
 if(vendorScene==='wan'){
  sourceRow.code='VPN-003';sourceRow.https_success=0;
  status.uplink_observation={time:stamp,state:'DOWN'};
  Object.assign(coordination,{state:'HOLD',code:'UPLINK-LINK-DOWN'});
 }
 if(vendorScene==='same-tunnel'){
  settings.plan_target_tunnel=settings.plan_source_tunnel;
  Object.assign(coordination,{target_tunnel:settings.plan_source_tunnel,state:'HOLD',code:'VENDOR-SAME-TUNNEL',transition:null});
 }
 status.vendor_observation={version:1,time:stamp,groups,events:observedEvents,scope:'synthetic configured-identity observations only'};
 status.failover_plan={mode:'dry-run',state:coordination.code,coordination,source:sourceRow.id,target:'b',recommendation:null,applied:false,native_apply:false,ready_to_apply:false};
 status.decision_explanation={diagnosis:{code:vendorScene==='wan'?'UPLINK-LINK-DOWN':vendorScene==='changed'||vendorScene==='pending'?'VENDOR-SETTLING':'VPN-PROBE-HEALTHY'},
  source:sourceRow.id,target:'b',coordination,required_failures:3,required_successes:2,source_failure_streak_met:false,reserve_success_streak_met:true};
 status.samples=profiles.filter(p=>p.interface).flatMap(p=>[0,30,60].map(age=>({id:p.id,time:stamp-age,code:p.code,dns_ok:p.dns_ok,https_success:p.https_success,
  interface:p.interface,vendor_tunnel_id:p.vendor_tunnel_id,vendor_generation:p.vendor_generation})));
 if(vendorScene==='stale'){
  status.time=stamp-600;status.native_failover.time=stamp-600;status.vendor_observation.time=stamp-600;coordination.time=stamp-600;
  groups.forEach(g=>g.time=stamp-600);profiles.forEach(p=>p.time=stamp-600);
 }
}
fetch('/preview-module.js',{cache:'no-store'}).then(r=>r.text()).then(s=>new Function(s)()).then(v=>v.load().then(d=>v.render(d))).then(n=>document.getElementById('app').append(n)).catch(e=>document.getElementById('app').textContent='OFFLINE FIXTURE ERROR: '+e.message);
const refreshFixture=()=>{const stamp=Date.now()/1000;status.time=stamp;status.native_failover.time=stamp;profiles.forEach(p=>p.time=stamp);return window.fixturePoll?.();};
for(const [caption,handler] of [['Refresh fixture',refreshFixture],['Mark selected failed',()=>{profiles[1].code='DNS-001';profiles[1].dns_ok=false;profiles[1].https_success=0;return refreshFixture();}],['Recover selected',()=>{profiles[1].code=null;profiles[1].dns_ok=true;profiles[1].https_success=2;return refreshFixture();}],
['Scenario: normal',()=>{for(const p of [profiles[0],profiles[1]]){p.code=null;p.dns_ok=true;p.https_success=2;}Object.assign(status.native_failover,{state:'OBSERVING',certified:true,source:'a',target:'b'});return refreshFixture();}],
['Scenario: primary fails',()=>{const p=profiles[0];p.code='DNS-001';p.dns_ok=false;p.https_success=0;profiles[1].code=null;profiles[1].dns_ok=true;profiles[1].https_success=2;Object.assign(status.native_failover,{state:'COMMITTED',certified:true,source:'a',target:'b'});return refreshFixture();}],
['Scenario: primary recovered',()=>{const p=profiles[0];p.code=null;p.dns_ok=true;p.https_success=2;Object.assign(status.native_failover,{state:'OBSERVING',certified:true,source:'a',target:'b'});return refreshFixture();}]])if(!window.HV_SCN||window.HV_SCN==='legacy')document.getElementById('fixture-banner').appendChild(E('button',{type:'button',click:handler},caption));
// a12-82: the scenario bar of the own VPN preview (fixture-own.js), outside the page; ?bar=0 hides it (the screenshots of the product)
if(window.fixtureBar)window.fixtureBar(document.getElementById('fixture-banner'));if(new URLSearchParams(location.search).get('bar')==='0')document.getElementById('fixture-banner')?.remove();

if(new URLSearchParams(location.search).get('rpc')==='pending'){
 const controls=E('aside',{'class':'qa-pending-controls'},[
 E('strong',{},'SYNTHETIC RPC CONTROL '),
 E('button',{type:'button',click:()=>{if(window.fixturePending){window.fixturePending.reject(new Error('OFFLINE-PRIVATE-FAILURE'));window.fixturePending=null;}}},'Fail pending save'),
 E('button',{type:'button',click:()=>{if(window.fixturePending){window.fixturePending.resolve({saved:true});window.fixturePending=null;}}},'Complete pending save')]);document.body.appendChild(controls);
}
