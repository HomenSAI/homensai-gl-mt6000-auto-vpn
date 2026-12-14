// a12-82 (owner 26.11.2026): «Держать страну» on the page «Линии и правила» (module ovservers<N>.js): the setting on the pair card and on every
// lane card, «after N minutes allow leaving per the list» with the minutes, the state of the wait with its code (VPN-OWN-194/195/196), the
// staged edit -> ONE operation {op:'hold'} behind «Сохранить», an older backend without lines[].hold shows nothing. No browser, no router.
'use strict';
const fs=require('fs'),vm=require('vm'),path=require('path'),assert=require('assert');
const {ROOT,app}=require('./approved_page');
const number=app.ui_module.replace('dashboard','');
const src=fs.readFileSync(path.join(ROOT,'router/files/www/luci-static/resources/homensai-vpn/ovservers'+number+'.js'),'utf8');
const esc=s=>String(s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const flush=()=>new Promise(r=>setTimeout(r,10));
const plain=x=>JSON.parse(JSON.stringify(x));

function fixture(hold){
  const S=(id,st,x)=>Object.assign({id,proto:'wg',name:'n-'+id,host:'198.51.100.'+id.slice(1),host_name:null,port:51820,transport:'udp',country:'de',account:'i1',psk:false,origin:'gl',enabled:true,usable:true,code:null,
    leaving:null,state:st,pause_left:null,n:1,lines:[],carries:[],reserves:[],answers:null,failures:null,first_answer_s:null,ping_ms:null,ping_ago:null},x||{});
  const L=[{line:'c1',role:'pair',set:null,name:null,enabled:true,order:0,active:'t1',primary:'t1',end:'block',off:'pair',fallback:null,other_protocol:true,
      members:[{tunnel:'t1',proto:'wg',dev:'ovw1',server:'s2',countries:['de'],servers:['s1','s2'],other:[],walk:['s1']},{tunnel:'v1',proto:'ovpn',dev:'ovo1',server:'h1',countries:null,servers:['h1'],other:[],walk:[]}]},
    {line:'c2',role:'lane',set:'youtube',name:'YouTube',enabled:true,order:1,active:'t2',primary:null,end:'block',off:'pair',fallback:{on:true,countries:['nl','pl'],locked:false},other_protocol:false,
      members:[{tunnel:'t2',proto:'wg',dev:'ovw2',server:'s3',countries:['nl'],servers:['s3'],other:[],walk:[]}]}];
  if(hold)L.forEach(l=>{if(hold[l.line]!==undefined)l.hold=hold[l.line];});
  return {done:true,code:null,api:1,rev:7,mode:'on',limits:{},order:{wg:{mode:'fastest',mode_own:false,pin:null,ids:['s1','s2','s3']},ovpn:{mode:'list',mode_own:true,pin:null,ids:['h1']}},
    accounts:[{id:'i1',servers:3}],profiles:[{id:'v1',servers:1,login:true}],
    servers:[S('s1','alive'),S('s2','carrier',{carries:['c1']}),S('s3','carrier',{country:'nl',carries:['c2']}),S('h1','reserve',{proto:'ovpn',profiles:['v1'],reserves:['c1'],country:'de'})],
    lines:L,removed:[],last_edit:null,unsupported:['devices','dns_rework','lane_create']};
}
function mod(lang,answer){
  const log=[],dlgs=[];
  const ctx={t:(ru,en)=>lang==='ru'?ru:en,esc,fmtTime:()=>'12:00',toast:()=>{},later:f=>setTimeout(f,0),dlg:o=>{dlgs.push(o);return o;},
    rpcCall:(method,params)=>(...args)=>{const q={method};(params||[]).forEach((k,i)=>{q[k]=args[i];});log.push(plain(q));try{return Promise.resolve(answer(q,log));}catch(e){return Promise.reject(e);}}};
  const box={baseclass:{extend:o=>o},setTimeout,Promise};vm.createContext(box);
  const api=vm.runInContext('(function(){'+src.replace(/^\/\/.*\n'use strict';\n'require baseclass';\n/m,'')+'})()',box).create(Object.assign(ctx,{ownStatus:()=>ctx.rpcCall('ownvpn_status',[])()}));
  return {api,T:api._t,log,dlgs,open:()=>api.open(null,{}),edits:()=>log.filter(x=>x.action==='edit')};
}
const OFF={on:false,country:null,leave:false,after:30,to:null,state:'off',code:null,waited:null,left:null};
const ok=h=>q=>(q.action==='servers_get'||q.part==='servers')?fixture(h):{done:true,code:'VPN-OWN-170',rev:8,results:[],leaving:[],notes:[]};
(async()=>{
  assert(src.includes("'VPN-OWN-194'")&&src.includes("'VPN-OWN-195'")&&src.includes("'VPN-OWN-196'"),'the codes are known to the page');
  for(const lang of ['ru','en']){
    const ru=lang==='ru';
    // an older backend (no lines[].hold): nothing shown, nothing sent
    let m=mod(lang,ok());await m.open();m.T.run('view',{v:'rules'});
    assert(!m.T.html().includes('data-sv="hold"'),lang+' older backend: no hold control');
    // the default: off on the pair and on the lane, a control on both cards
    m=mod(lang,ok({c1:OFF,c2:Object.assign({},OFF)}));await m.open();m.T.run('view',{v:'rules'});let h=m.T.html();
    assert.strictEqual((h.match(/data-sv="hold"/g)||[]).length,2,lang+' the control on the pair card and on the lane card');
    assert(h.includes(ru?'Держать страну':'Hold the country')&&h.includes(ru?'Выключено: при отказе линия может уйти':'Off: on a failure the line may go'),lang+' off by default');
    if(!ru)assert(!/[А-Яа-яЁё]/.test(h),'EN has no Russian: '+(h.match(/.{30}[А-Яа-яЁё]+.{10}/)||[])[0]);
    // the window: country preselected from the carrier, minutes field, the pair has its own leave order
    m.T.run('hold',{l:'c1'});const d=m.dlgs[m.dlgs.length-1];
    assert(d.body.includes('data-hon')&&d.body.includes('data-hcc')&&d.body.includes('data-hlv')&&/data-hmin min="1" max="1440"[^>]*value="30"/.test(d.body)&&d.body.includes('data-hoe'),lang+' pair window');
    assert(/<option value="de" selected>/.test(d.body),lang+' the carrier country preselected');
    m.T.run('hold',{l:'c2'});const d2=m.dlgs[m.dlgs.length-1];
    assert(!d2.body.includes('data-hoe')&&d2.body.includes(ru?'Порядок ухода':'The leave order')&&d2.body.includes(ru?'Нидерланды':'Netherlands'),lang+' a lane leaves by its fallback countries');
    // validation
    assert.strictEqual(typeof m.T.holdCommit('c1',{on:true,country:null,leave:false,after:30,to:null}),'string',lang+' a country is needed');
    assert.strictEqual(typeof m.T.holdCommit('c1',{on:true,country:'de',leave:true,after:0,to:null}),'string',lang+' minutes 1..1440');
    assert.strictEqual(typeof m.T.holdCommit('c1',{on:true,country:'de',leave:true,after:2.5,to:null}),'string',lang+' whole minutes');
    assert.strictEqual(typeof m.T.holdCommit('c1',{on:true,country:'de',leave:true,after:45,to:[]}),'string',lang+' an empty list');
    assert.strictEqual(m.edits().length,0,lang+' nothing written yet');
    // staged: one operation per line behind «Сохранить»
    assert.strictEqual(m.T.holdCommit('c1',{on:true,country:'de',leave:true,after:45,to:['pl','nl']}),true);
    assert.strictEqual(m.T.holdCommit('c2',{on:true,country:'nl',leave:false,after:30,to:['xx']}),true);
    h=m.T.html();assert(h.includes(ru?'изменено, не сохранено':'changed, not saved'),lang+' pending shown');
    assert(m.T.holdHTML('c1').includes(ru?'Через 45 мин ожидания':'After 45 min of waiting')&&m.T.holdHTML('c1').includes(ru?'Польша (pl) → Нидерланды (nl)':'Poland (pl) → Netherlands (nl)'),lang+' the draft on the card');
    const ops=m.T.build().ops;
    assert.deepStrictEqual(plain(ops),[{op:'hold',line:'c1',on:true,leave:true,after:45,country:'de',countries:['pl','nl']},{op:'hold',line:'c2',on:true,leave:false,after:30,country:'nl'}],lang+' the operations');
    m.T.save();await flush();await flush();
    assert.strictEqual(m.edits().length,1,lang+' one write');
    // back to the router's value = no edit
    m=mod(lang,ok({c1:OFF}));await m.open();m.T.holdCommit('c1',{on:true,country:'de',leave:false,after:30,to:null});m.T.holdCommit('c1',{on:false,country:null,leave:false,after:30,to:null});
    assert.deepStrictEqual(Object.keys(m.T.state().E),[],lang+' an edit equal to the router value disappears');
    // the states of the wait with their codes
    const W={on:true,country:'de',leave:true,after:30,to:['pl'],state:'wait',code:'VPN-OWN-194',waited:120,left:1680};
    m=mod(lang,ok({c1:W,c2:{on:true,country:'nl',leave:false,after:30,state:'out',code:'VPN-OWN-195'}}));await m.open();m.T.run('view',{v:'rules'});h=m.T.html();
    assert(h.includes('VPN-OWN-194')&&h.includes('005-015-194')&&h.includes(ru?'Ждём 2 мин':'Waiting 2 min')&&h.includes(ru?'до ухода 28 мин':'until leaving 28 min'),lang+' wait + code + minutes');
    assert(h.includes('VPN-OWN-195')&&h.includes('005-015-195'),lang+' left + code');
    m=mod(lang,ok({c1:Object.assign({},W,{state:'away',code:null})}));await m.open();m.T.run('view',{v:'rules'});
    assert(m.T.html().includes('VPN-OWN-196'),lang+' away: comes back');
    // Lua shapes: nulls omitted, an empty list as {}
    m=mod(lang,ok({c1:{on:true,country:'de',after:30,to:{},state:'hold'}}));await m.open();m.T.run('view',{v:'rules'});
    assert(m.T.html().includes(ru?'Уход в другие страны выключен':'Leaving to other countries is off'),lang+' Lua shape');
    assert.deepStrictEqual(plain(m.T.val('hold','c1')),{on:true,country:'de',leave:false,after:30,to:null},lang+' {} = any');
    // a Stable lane keeps its country: the leave switch is locked
    m=mod(lang,q=>{if((q.action!=='servers_get'&&q.part!=='servers')&&q.part!=='servers')return {done:true};const f=fixture({c2:Object.assign({},OFF)});f.lines[1].fallback.locked=true;return f;});await m.open();
    m.T.run('hold',{l:'c2'});assert(/data-hlv[^>]* disabled/.test(m.dlgs[m.dlgs.length-1].body),lang+' stable: leave locked');
    assert.strictEqual(typeof m.T.holdCommit('c2',{on:true,country:'nl',leave:true,after:30,to:null}),'string',lang+' stable: no leave');
    assert.strictEqual(m.T.holdCommit('c2',{on:true,country:'nl',leave:false,after:30,to:null}),true,lang+' stable: holding is fine');
  }
  console.log('PASS: a12-82 hold the country on the page');
})().catch(e=>{console.error(e);process.exit(1);});
