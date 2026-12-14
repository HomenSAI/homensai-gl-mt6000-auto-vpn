// a12-111 (Proton lane test 30.11, private/fix-a1270/PROTON-LANE-TEST.ru.md; BACKLOG-110 item 32): the optional module ovservers<N>.js -
// «Удалить аккаунт…» (staged, op account_remove after the server removals; refused while servers use it, VPN-OWN-661), «+ Новая полоса…»
// (its own command {op:'lane_create'}, only when the backend no longer lists lane_create as unsupported) and the VPN-OWN-179 note of a
// members change (server -> tunnel). No browser, no router.
'use strict';
const fs=require('fs'),vm=require('vm'),path=require('path'),assert=require('assert');
const {ROOT,app}=require('./approved_page');
const number=app.ui_module.replace('dashboard','');
const src=fs.readFileSync(path.join(ROOT,'router/files/www/luci-static/resources/homensai-vpn/ovservers'+number+'.js'),'utf8');
const esc=s=>String(s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const flush=()=>new Promise(r=>setTimeout(r,10));
const plain=x=>JSON.parse(JSON.stringify(x));

assert(src.includes("{op:'account_remove',account:e.k}")&&src.includes("op:'lane_create'"),'both operations are built');
assert(!/private_key|key:i/.test(src.replace(/private_key:[^,}]*/g,'')),'no key field is read for an account removal');

function fixture(over){
  const S=(id,x)=>Object.assign({id,proto:'wg',name:'n-'+id,host:'198.51.100.'+id.slice(1),host_name:null,port:51820,transport:'udp',country:'de',account:'i1',psk:false,origin:'gl',enabled:true,usable:true,code:null,leaving:null,state:'alive',pause_left:null,n:1,lines:[],carries:[],reserves:[],answers:1,failures:0,first_answer_s:.3,ping_ms:20,ping_ago:60},x||{});
  return Object.assign({done:true,code:null,api:1,rev:7,mode:'on',limits:{servers_per_wg:32,servers_total:256,ops:200,name:64},
    order:{wg:{mode:'fastest',mode_own:false,pin:null,ids:['s1','s2','s40']},ovpn:{mode:'fastest',mode_own:false,pin:null,ids:[]}},
    accounts:[{id:'i1',provider:'nordvpn',servers:2},{id:'i2',provider:'wg',servers:1},{id:'i3',provider:'wg',servers:0}],profiles:[],
    servers:[S('s1',{carries:['c1']}),S('s2'),S('s40',{account:'i2',name:'proton-us-free-125',host:'194.180.33.3',country:'us',origin:'file'})],
    lines:[{line:'c1',role:'pair',set:null,name:null,enabled:true,order:0,active:'t1',primary:'t1',end:'block',off:'pair',fallback:null,other_protocol:true,members:[{tunnel:'t1',proto:'wg',dev:'ovw1',server:'s1',countries:['de'],servers:['s1','s2'],other:[],walk:['s2']}]},
      {line:'c2',role:'lane',set:'dst_net676',name:'Украина',enabled:true,order:1,active:'t2',primary:null,end:'block',off:'pair',fallback:{on:false,countries:null,locked:false},other_protocol:false,
        members:[{tunnel:'t2',proto:'wg',dev:'ovw2',server:'s2',countries:null,servers:['s2'],other:[],walk:[]},{tunnel:'v2',proto:'ovpn',dev:'ovo2',server:null,countries:null,servers:[],other:[],walk:[]}]}],
    removed:[],last_edit:null,unsupported:['devices','dns_rework']},over||{});
}
function mod(lang,answer){
  const log=[],dlgs=[],toasts=[];
  const ctx={t:(ru,en)=>lang==='ru'?ru:en,esc,fmtTime:()=>'12:00',toast:x=>toasts.push(x),later:f=>setTimeout(f,0),dlg:o=>{dlgs.push(o);return o;},
    rpcCall:(method,params)=>(...args)=>{const q={method};(params||[]).forEach((k,i)=>{q[k]=args[i];});log.push(plain(q));try{return Promise.resolve(answer(q,log));}catch(e){return Promise.reject(e);}}};
  const box={baseclass:{extend:o=>o},setTimeout,Promise};vm.createContext(box);
  const api=vm.runInContext('(function(){'+src.replace(/^\/\/.*\n'use strict';\n'require baseclass';\n/m,'')+'})()',box).create(Object.assign(ctx,{ownStatus:()=>ctx.rpcCall('ownvpn_status',[])()}));
  return {api,T:api._t,log,dlgs,toasts,open:()=>api.open(null,{}),calls:a=>log.filter(x=>x.action===a)};
}
const fakeD=checked=>{const d={said:[],q:()=>({checked}),say:x=>d.said.push(x)};return d;};
// the «New lane» dialog without a DOM: [data-ln="k"] -> {value, checked}; [data-ln-t] / [data-ln-s] -> the ticked boxes
function laneD(v){
  const box=(a,id,on)=>({checked:on,getAttribute:k=>k===a?id:null});
  const d={said:[],say:x=>d.said.push(x),
    q:s=>{const m=s.match(/data-ln="(\w+)"/);if(!m)return null;const k=m[1];return k==='op'?{checked:!!v.op}:{value:v[k]==null?'':v[k]};},
    all:s=>s==='[data-ln-t]'?['t1','t2','v2'].map(id=>box('data-ln-t',id,(v.members||[]).includes(id))):s==='[data-ln-s]'?['s1','s2','s40'].map(id=>box('data-ln-s',id,(v.new_wg||[]).includes(id))):[]};
  return d;
}
const done=(x)=>Object.assign({done:true,code:'VPN-OWN-170',rev:8,results:[],leaving:[],notes:[]},x||{});
(async()=>{
  for(const lang of ['ru','en']){
    const ru=lang==='ru';
    // ---------- «Удалить аккаунт…» ----------
    let m=mod(lang,q=>(q.action==='servers_get'||q.part==='servers')?fixture():q.action==='edit'?done({results:[{i:0,code:'VPN-OWN-660',id:'i3'}]}):{});
    await m.open();let h=m.T.html();
    assert(/data-sv="acrm" data-id="i1" disabled/.test(h)&&/data-sv="acrm" data-id="i2" disabled/.test(h),lang+' an account with servers: the button is off');
    assert(/data-sv="acrm" data-id="i3">/.test(h),lang+' an account without servers can be removed');
    m.T.run('acrm',{id:'i2'});let D=m.dlgs[m.dlgs.length-1];
    assert(!D.buttons&&D.body.includes('VPN-OWN-661')&&D.body.includes('s40'),lang+' in use: only the explanation with its servers');
    m.T.run('acrm',{id:'i3'});D=m.dlgs[m.dlgs.length-1];
    assert(D.body.includes('secrets.prev.json')&&D.body.includes('VPN-OWN-660'),lang+' the dialog says where the key is erased');
    D.buttons[1].fn(fakeD(true));h=m.T.html();
    assert(h.includes(ru?'будет удалён после «Сохранить»':'will be removed after «Save»')&&/data-sv="acrmundo" data-id="i3"/.test(h),lang+' staged');
    m.T.run('acrmundo',{id:'i3'});assert.deepStrictEqual(Object.keys(m.T.state().E),[],lang+' undone');
    m.T.run('acrm',{id:'i3'});m.dlgs[m.dlgs.length-1].buttons[1].fn(fakeD(true));
    m.T.run('ltoggle',{l:'c2',checked:false});
    m.T.save();for(let i=0;i<4;i++)await flush();
    let ops=m.calls('edit')[0].ops;
    assert.deepStrictEqual(ops[ops.length-1],{op:'account_remove',account:'i3'},lang+' the account removal goes after the other edits');
    assert(m.T.state().msg.includes('VPN-OWN-660'),lang+' the result code shown');
    // a refusal names the users
    m=mod(lang,q=>(q.action==='servers_get'||q.part==='servers')?fixture():q.action==='edit'?{done:false,code:'VPN-OWN-193',why:'ops',rev:7,errors:[{i:0,field:'account',code:'VPN-OWN-661',why:'in_use',users:['s40','t2']}]}:{});
    await m.open();m.T.run('acrm',{id:'i3'});m.dlgs[m.dlgs.length-1].buttons[1].fn(fakeD(true));m.T.save();for(let i=0;i<4;i++)await flush();
    h=m.T.html();
    assert(h.includes('VPN-OWN-661')&&h.includes('s40, t2')&&h.includes(ru?'аккаунт ещё используется':'the account is still in use'),lang+' the users are named');
    // ---------- «+ Новая полоса…» ----------
    m=mod(lang,q=>(q.action==='servers_get'||q.part==='servers')?fixture({unsupported:['devices','dns_rework','lane_create']}):{});
    await m.open();m.T.run('view',{v:'rules'});
    assert(!m.T.html().includes('data-sv="lnew"'),lang+' an older backend: the button stays «later»');
    let rev=7;
    m=mod(lang,q=>(q.action==='servers_get'||q.part==='servers')?fixture({rev}):q.action==='edit'?(rev=8,done({rev:8,results:[{i:0,code:'VPN-OWN-662',id:'c3'}]})):{});
    await m.open();m.T.run('view',{v:'rules'});h=m.T.html();
    assert(h.includes('data-sv="lnew"'),lang+' the button is there');
    m.T.run('lnew');D=m.dlgs[m.dlgs.length-1];
    assert(D.body.includes('data-ln-t="t2"')&&D.body.includes('data-ln-t="v2"')&&D.body.includes('data-ln-s="s40"')&&D.body.includes('VPN-OWN-662'),lang+' tunnels and servers offered');
    let d=laneD({list:'  ',members:['t2']});assert.strictEqual(D.buttons[1].fn(d),false);assert(d.said.length===1,lang+' no sites: said');
    d=laneD({list:'example.com',members:[]});assert.strictEqual(D.buttons[1].fn(d),false);assert(d.said[0].includes(ru?'не выбран ни один туннель':'no tunnel chosen'),lang+' no tunnel');
    d=laneD({list:'example.com',members:['t1','t2']});assert.strictEqual(D.buttons[1].fn(d),false);assert(d.said[0].includes(ru?'два туннеля одного протокола':'two tunnels of one protocol'),lang+' one per protocol');
    assert.strictEqual(m.calls('edit').length,0,lang+' nothing sent with a mistake');
    d=laneD({name:'Proton',list:'example.com\n34.160.111.145',members:['v2'],new_wg:['s40'],op:true,place:'first'});
    assert.notStrictEqual(D.buttons[1].fn(d),false,lang+' sent: the dialog closes');
    for(let i=0;i<4;i++)await flush();
    assert.strictEqual(m.calls('edit').length,1,lang+' one call');
    const e=m.calls('edit')[0];
    assert.strictEqual(e.base,7,lang+' the revision the owner saw');
    assert.deepStrictEqual(e.ops,[{op:'lane_create',list:'example.com\n34.160.111.145',place:'first',other_protocol:true,name:'Proton',members:['v2'],new_wg:['s40']}],lang+' the operation');
    assert(m.T.state().msg.includes('VPN-OWN-662'),lang+' created');
    // unsaved edits first
    m=mod(lang,q=>(q.action==='servers_get'||q.part==='servers')?fixture():{});
    await m.open();m.T.run('ltoggle',{l:'c2',checked:false});m.T.run('lnew');D=m.dlgs[m.dlgs.length-1];
    assert(!D.buttons&&D.body.includes(ru?'несохранённые правки':'unsaved edits'),lang+' draft first');
    // ---------- VPN-OWN-179 of a members change: server -> tunnel ----------
    m=mod(lang,q=>(q.action==='servers_get'||q.part==='servers')?fixture():q.action==='edit'?done({leaving:['s1'],notes:[{i:0,code:'VPN-OWN-179',server:'s1',tunnel:'t1'}]}):{});
    await m.open();m.T.run('ltoggle',{l:'c2',checked:false});m.T.save();for(let i=0;i<4;i++)await flush();
    const msg=m.T.state().msg;
    assert(msg.includes('VPN-OWN-179')&&msg.includes('n-s1 (s1)')&&!msg.includes('undefined'),lang+' the leaving server named: '+msg);
    if(!ru){
      m=mod(lang,q=>(q.action==='servers_get'||q.part==='servers')?fixture():{});await m.open();
      let all=m.T.html();m.T.run('view',{v:'rules'});all+=m.T.html();m.T.run('lnew');all+=m.dlgs[m.dlgs.length-1].body;m.T.run('view',{v:'srv'});m.T.run('acrm',{id:'i3'});all+=m.dlgs[m.dlgs.length-1].body;
      all=all.replace(/Украина|>УК</g,'');
      assert(!/[А-Яа-яЁё]/.test(all),'EN has no Russian: '+((all.match(/.{30}[А-Яа-яЁё]+.{30}/)||[])[0]));
    }
  }
  console.log('PASS a12-111 account removal, lane creation, 179 of a members change');
})().catch(e=>{console.error(e);process.exit(1);});
