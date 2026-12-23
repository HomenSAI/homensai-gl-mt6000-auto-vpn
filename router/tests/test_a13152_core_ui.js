// a13-152 «единое ядро» (owner 23.12.2026 «главное, чтобы веб-интерфейс соответствовал реальности»): the page says what the router's one state says
//   - a dead line is red on «Серверы и линии», a checked one amber, an old state grey: the answer's lines[].core, never «it stands on a server»;
//   - «рабочих X из Y» of a line is the count of the state; «Последний код» is the newest event; «Ядро данных» shows the age and the self-check;
//   - an old state leaves no green tile; the module silent from the start = «режим неизвестен», never «GL»
'use strict';
const fs=require('fs'),vm=require('vm'),path=require('path'),assert=require('assert');
const {load,strip,ROOT,app}=require('./approved_page');
const esc=s=>String(s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const flush=()=>new Promise(r=>setTimeout(r,30));
const plain=x=>JSON.parse(JSON.stringify(x));
const number=app.ui_module.replace('dashboard','');
const src=fs.readFileSync(path.join(ROOT,'router/files/www/luci-static/resources/homensai-vpn/ovservers'+number+'.js'),'utf8');
const H0=Math.floor(1765598400/3600)*3600-23*3600;
function hours(){const h=[];for(let i=0;i<24;i++)h.push({from:H0+i*3600,to:H0+(i+1)*3600,observed_s:i===23?3600:0,down_s:i===23?100:0,by_path:i===23?{'NordVPN|wg|0|0':3500}:{}});return h;}
function state(over){
  const s={meta:{v:1,seq:7,boot:'b1',made_at:1765600000,up:500,daemon:{alive:true,pid_ok:true,pid:9},clock_synced:true,fresh:true,stale_reason:null,tick_s:10,stale_after_s:30,source:'daemon',age_s:2},
    headline:{level:'ok',key:'ok',code:null,numeric:null,text:'VPN работает',text_en:'VPN works',icons:['wg']},
    mode:{now:'own',raw:'on',switching:null,full_control:null},internet:{lan:'up',wan:'up',via:null,down_since:null},protection:{state:'ok'},
    pair:{channel:'c1',carrier:{tunnel:'t1',proto:'wg',state:'alive',why:'answers',server:'s1',name:'de1.example',host:'203.0.113.1',port:51820,country:'de',provider:'NordVPN',
        since:1765599000,facts:{tunnel:{ms:40,loss:0},icmp:null},servers:{n:2,alive:2,unchecked:0,dead:0},lane:null},
      reserve:{tunnel:'v1',proto:'ovpn',state:'dead',why:'fails',server:null,name:'nl1.example',host:'198.51.100.1',port:1194,country:'nl',provider:'NordVPN',since:null,
        facts:{tunnel:{ms:null,loss:null},icmp:null},servers:{n:2,alive:0,unchecked:0,dead:2},lane:null},bridge:{on:true,active:false,via:null,from:null,since:null,budget_spent:false}},
    lanes:[{id:'c2',n:1,set:'dst_net1',name:'Украина: банки',enabled:true,state:'alive',why:'answers',via:{tunnel:'t2',server:'s5',name:'ua71.example',proto:'wg',follow:false},
        country:'ua',targets:{domains:16,nets:0},hold:null,since:1765599500,facts:{tunnel:{ms:63,loss:0}}},
      {id:'c3',n:2,set:'dst_net2',name:'Польша',enabled:true,state:'dead',why:'fails',via:{tunnel:'t3',server:'s7',name:'pl1.example',proto:'wg',follow:false},
        country:'pl',targets:{domains:4,nets:0},hold:null,since:null,facts:{tunnel:{ms:null,loss:null}}}],
    servers:[{id:'s1',name:'de1.example',host:'203.0.113.1',proto:'wg',provider:'NordVPN',country:'de',tunnel:'t1',role:'carrier',state:'alive',why:'answers',since:1765599000,facts:{icmp:{ms:41,loss:0,at:1765599990,old:false},tunnel:{ms:40,loss:0},probe:null}},
      {id:'s5',name:'ua71.example',host:'203.0.113.5',proto:'wg',provider:'NordVPN',country:'ua',tunnel:'t2',role:'lane',state:'alive',why:'answers',since:1765599500,facts:{icmp:null,tunnel:{ms:63,loss:0},probe:null}},
      {id:'h1',name:'nl1.example',host:'198.51.100.1',proto:'ovpn',provider:'NordVPN',country:'nl',tunnel:'v1',role:'spare',state:'dead',why:'probe',since:null,facts:{icmp:null,tunnel:null,probe:{result:'dead'}}},
      {id:'h2',name:'nl2.example',host:'198.51.100.2',proto:'ovpn',provider:'NordVPN',country:'nl',tunnel:'v1',role:'spare',state:'dead',why:'probe',since:null,facts:{icmp:null,tunnel:null,probe:{result:'dead'}}}],
    ovpn_hosts:{total:2,answer:0,silent:2,unchecked:0,silent_names:['nl1.example','nl2.example'],none_answered:true,checked_at:1765599900},
    stats24:{window:{from:H0,to:H0+86400},observed_s:3600,vpn_s:3500,down_s:100,vpn_pct:97.2,gaps:{n:1,longest_s:100,now_down_since:null},
      transitions:{n:3,avg_s:4.2,max_s:null,gap_s:6,complete:true},hours:hours(),traffic:null},
    journal:{rev:'1765599990|490#1',tail:[{id:'1765599990|490#1',t:1765599990,code:'VPN-OWN-034',numeric:'005-015-034',fields:'tunnel=t1',n:1,level:'s',short:false}]},
    news:null,
    detail:{mode:'on',clock:500,channels:[{channel:'c1',role:'pair',tunnel:'t1',server:'s1'}],tunnels:[],ovpn:{},servers:[],lanes:[],events:[],settings:{bridge:'on'}}};
  return Object.assign(s,over||{});
}
async function page(lang,st){
  const p=load({lang,answers:{ownvpn_state:()=>JSON.parse(JSON.stringify(st))}});
  p.T.B.ovcard();await flush();p.T.snap();
  return p;
}
function fixture(over){
  const S=(id,st,ping,x)=>Object.assign({id,proto:'wg',name:'n-'+id,host:'198.51.100.'+id.slice(1),host_name:null,port:51820,transport:'udp',country:'de',account:'i1',psk:false,origin:'gl',enabled:true,usable:true,code:null,leaving:null,state:st,pause_left:st==='pause'?360:null,n:1,lines:[],carries:[],reserves:[],answers:1,failures:0,first_answer_s:.3,ping_ms:ping,ping_ago:ping==null?null:60},x||{});
  return Object.assign({done:true,code:null,api:1,rev:7,mode:'on',limits:{servers_per_wg:32,servers_total:256,ops:200,name:64},
    order:{wg:{mode:'fastest',mode_own:false,pin:null,ids:['s1','s2','s3','s4','s5','s6']},ovpn:{mode:'list',mode_own:true,pin:null,ids:['h1','h2']}},
    accounts:[{id:'i1',provider:'fixture',servers:6}],profiles:[{id:'v1',servers:2,login:true}],
    servers:[S('s1','off',5,{enabled:false}),S('s2','dead',10),S('s3','pause',11),S('s4','unknown',null),S('s5','alive',50),S('s6','carrier',60,{carries:['c1']}),S('h1','reserve',30,{proto:'ovpn',profiles:['v1'],reserves:['c1']}),S('h2','alive',20,{proto:'ovpn',profiles:['v1'],transport:'tcp',port:443,country:'qx'})],
    lines:[{line:'c1',role:'pair',set:null,name:null,enabled:true,order:0,active:'t1',primary:'t1',end:'block',off:'pair',fallback:null,other_protocol:true,members:[{tunnel:'t1',proto:'wg',dev:'ovw1',server:'s6',countries:['de'],servers:['s1','s2','s3','s4','s5','s6'],other:[],walk:['s5']},{tunnel:'v1',proto:'ovpn',dev:'ovo1',server:'h1',countries:null,servers:['h1','h2'],other:[],walk:['h2']}]},
      {line:'c2',role:'lane',set:'youtube',name:'YouTube',enabled:true,order:1,active:'t2',primary:null,end:'block',off:'pair',fallback:{on:true,countries:['nl','pl'],locked:false},other_protocol:false,members:[{tunnel:'t2',proto:'wg',dev:'ovw2',server:'s5',countries:['de'],servers:['s5'],other:[],walk:[]}]},
      {line:'c3',role:'lane',set:'bank',name:'Bank',enabled:false,order:2,active:'t3',primary:null,end:'block',off:'pair',fallback:{on:false,countries:null,locked:true},other_protocol:false,members:[{tunnel:'t3',proto:'wg',dev:'ovw3',server:null,countries:['de'],servers:['s5'],other:[],walk:[]}]}],
    removed:[{key:'wg:203.0.113.9:51820:k',proto:'wg',name:'old',host:'203.0.113.9',port:51820}],last_edit:null,unsupported:['devices','dns_rework','lane_create']},over||{});
}
function mod(lang,answer,hooks,extra){
  const log=[],toasts=[],dlgs=[];
  const ctx={t:(ru,en)=>lang==='ru'?ru:en,esc,fmtTime:()=>'12:00',toast:x=>toasts.push(x),later:f=>setTimeout(f,0),dlg:o=>{dlgs.push(o);return extra&&extra.dlg?extra.dlg(o):o;},
    rpcCall:(method,params)=>(...args)=>{const q={method};(params||[]).forEach((k,i)=>{q[k]=args[i];});log.push(plain(q));try{return Promise.resolve(answer(q,log));}catch(e){return Promise.reject(e);}}};
  const box=Object.assign({baseclass:{extend:o=>o},setTimeout,Promise},extra&&extra.box);vm.createContext(box);
  const api=vm.runInContext('(function(){'+src.replace(/^\/\/.*\n'use strict';\n'require baseclass';\n/m,'')+'})()',box).create(Object.assign(ctx,{ownStatus:()=>ctx.rpcCall('ownvpn_status',[])()}));
  return {api,T:api._t,log,toasts,dlgs,open:()=>api.open(null,hooks||{}),edits:()=>log.filter(x=>x.action==='edit')};
}
const ok=r=>q=>(q.action==='servers_get'||q.part==='servers')?fixture(r):{done:true,code:'VPN-OWN-170',rev:8,results:[],leaving:[],notes:[]};

(async()=>{
  for(const lang of ['ru','en']){
    const ru=lang==='ru';
    // ---------- «Серверы и линии» ----------
    const core=(st,x)=>Object.assign({state:st,why:null,tunnel:'t2',server:'s6',follow:false,servers:{n:3,alive:1,unchecked:0,dead:2,off:0}},x||{});
    const lines=(c2,srvState)=>{const f=fixture();f.lines[0].core=core('alive',{tunnel:'t1'});f.lines[1].core=c2;f.servers.push(Object.assign({},f.servers[5],{id:'s8',name:'n-s8',host:'198.51.100.8',state:srvState,carries:['c2'],reserves:[]}));return f;};
    for(const [c,srv,want] of [[core('dead'),'dead','r'],[core('alive'),'carrier','g'],[core('checking'),'checking','y'],[core('unchecked',{why:'stale'}),'unknown','n'],
      [core('alive',{follow:true,tunnel:'v1'}),'unknown','g']]){
      const m=mod(lang,()=>lines(c,srv));await m.open();m.T.run('view',{v:'rules'});const h=m.T.html()+(m.T.run('view',{v:'srv'}),m.T.html());
      const tile=(h.match(/data-ltile="c2" data-lst="(\w)"/)||[])[1];
      assert.strictEqual(tile,want,lang+' the tile of a line in state '+c.state+' ('+c.why+')');
      if(want==='r')assert(!/(используется|in use)<\/span>/.test((h.match(/data-ltile="c2"[\s\S]*?data-sv="topen"/)||[''])[0].replace(/не используется|not in use/g,'')),lang+' a dead line is not «in use»');
    }
    for(const [c,ru_,en_] of [[core('empty'),'нет адресов','no addresses'],[core('alive',{follow:true,tunnel:'t1'}),'едет за парой','rides the pair'],[core('dead'),'не отвечает','does not answer']]){
      const m=mod(lang,()=>lines(c,'carrier'));await m.open();m.T.run('view',{v:'srv'});const h=m.T.html();assert(h.includes(ru?ru_:en_),lang+' '+c.state+' in words');}
    {const f=lines(core('alive'),'carrier');f.lines[0].core=core('dead',{tunnel:'t1'});const m=mod(lang,()=>f);await m.open();m.T.run('view',{v:'rules'});const h=m.T.html(),i=h.search(/(Несёт трафик|Carries traffic)<\/dt>/);
      assert(i<0||/^.{0,60}lamp r/.test(h.slice(h.indexOf('<dd>',i))),lang+' «Now»: a dead carrier is red');}
    {const f=lines(core('alive'),'carrier');f.core={fresh:true,age_s:4,stale_after_s:30};let lost=false;
      const m=mod(lang,()=>{if(lost)throw new Error('gone');return f;});await m.open();const at=()=>{m.T.run('view',{v:'srv'});return (m.T.html().match(/data-ltile="c2" data-lst="(\w)"/)||[])[1];};
      assert.strictEqual(at(),'g',lang+' fresh');lost=true;m.T.state().B.at-=40000;await m.T.read();
      assert.strictEqual(at(),'n',lang+' the router does not answer: nothing stays green');assert(!/(несёт трафик|carries traffic)<\/span>/.test(m.T.html()),lang+' no server «carries»');}
    // ---------- «Главная», the panel, «Режим и мост» ----------
    const S=state();S.lanes[0].servers={n:6,alive:3,unchecked:1,dead:2,off:0};S.lanes[1].servers={n:1,alive:0,unchecked:0,dead:1,off:0};
    S.last_event={code:'VPN-OWN-034',numeric:'005-015-034',t:1765599990,id:'x'};S.meta.check={ok:true,bad:[]};
    let p=await page(lang,S),sn=p.T.infoSnap(),l=sn.lanes.list.filter(x=>x.id==='c2')[0];
    assert.deepStrictEqual([l.count,l.working],[6,3],lang+' the count of the state');
    const items=q=>[...q.T.B['sh.ind']().matchAll(/data-ind="([^"]+)" data-ind-st="([^"]+)" title="([^"]*)"/g)].map(m=>({id:m[1],st:m[2],val:m[3]})),item=(q,id)=>items(q).filter(x=>x.id===id)[0];
    assert.strictEqual(item(p,'core').st,'on',lang+' the core tile');
    assert(/№ 7/.test(item(p,'core').val),lang+' the number of the state: '+item(p,'core').val);
    S.meta.check={ok:false,bad:['server:carrier']};p=await page(lang,S);
    assert.strictEqual(item(p,'core').st,'warn',lang+' a contradiction is shown');assert(/server:carrier/.test(item(p,'core').val));
    S.detail.providers={state:'carrying',reserve:'proton',list:[{name:'proton',title:'Proton'}]};S.meta.fresh=false;S.meta.stale_reason='daemon';p=await page(lang,S);
    for(const x of items(p).filter(x=>['own','bridge','lanes','provider','netloss','sessions','core'].includes(x.id)))assert(x.st!=='on',lang+' an old state, a green tile: '+x.id);
    // ---------- the module does not answer from the start ----------
    p=load({lang,answers:{ownvpn_state:()=>{throw new Error('no answer');}}});p.T.B.ovcard();await flush();await flush();
    sn=p.T.infoSnap();assert.strictEqual(sn.lead,'unknown',lang+' no answer of the module: the mode is unknown, not GL');
  }
  console.log('PASS: a13-152 one core: lines, counts, the core tile, old states, no answer');
})().catch(e=>{console.error(e);process.exit(1);});
