// a12-86 (stand -83 LANES-C0-ANALYSIS; owner: channels and lanes added and removed at run time): the optional module ovservers<N>.js -
// «Заменить копию из GL…» (mode off only, a confirmation, {action:'replace', base: the revision the owner saw}, the result polled like
// «Обновить из GL»), «Удалить полосу…» (staged, op lane_remove, sent last) and the list of removed lanes («Разрешить из GL»). No browser,
// no router.
'use strict';
const fs=require('fs'),vm=require('vm'),path=require('path'),assert=require('assert');
const {ROOT,app}=require('./approved_page');
const number=app.ui_module.replace('dashboard','');
const src=fs.readFileSync(path.join(ROOT,'router/files/www/luci-static/resources/homensai-vpn/ovservers'+number+'.js'),'utf8');
const esc=s=>String(s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const flush=()=>new Promise(r=>setTimeout(r,10));
const plain=x=>JSON.parse(JSON.stringify(x));

assert(src.includes("call(['action','base'],'replace',B.rev)"),'the replacement sends the revision the owner saw');
assert((src.match(/'replace'/g)||[]).length>=1&&!/terms_accept|native_start|native_stop/.test(src),'no other command');

function fixture(over){
  const S=(id,x)=>Object.assign({id,proto:'wg',name:'n-'+id,host:'198.51.100.'+id.slice(1),host_name:null,port:51820,transport:'udp',country:'de',account:'i1',psk:false,origin:'gl',enabled:true,usable:true,code:null,leaving:null,state:'alive',pause_left:null,n:1,lines:[],carries:[],reserves:[],answers:1,failures:0,first_answer_s:.3,ping_ms:20,ping_ago:60},x||{});
  return Object.assign({done:true,code:null,api:1,rev:7,mode:'off',limits:{servers_per_wg:32,servers_total:256,ops:200,name:64},
    order:{wg:{mode:'fastest',mode_own:false,pin:null,ids:['s1','s2']},ovpn:{mode:'fastest',mode_own:false,pin:null,ids:[]}},
    accounts:[{id:'i1',provider:'fixture',servers:2}],profiles:[],
    servers:[S('s1',{carries:['c1']}),S('s2')],
    lines:[{line:'c1',role:'pair',set:null,name:null,enabled:true,order:0,active:'t1',primary:'t1',end:'block',off:'pair',fallback:null,other_protocol:true,members:[{tunnel:'t1',proto:'wg',dev:'ovw1',server:'s1',countries:['de'],servers:['s1','s2'],other:[],walk:['s2']}]},
      {line:'c2',role:'lane',set:'dst_net676',name:'Украина',enabled:true,order:1,active:'t2',primary:null,end:'block',off:'pair',fallback:{on:false,countries:null,locked:false},other_protocol:false,members:[{tunnel:'t2',proto:'wg',dev:'ovw2',server:'s2',countries:['de'],servers:['s2'],other:[],walk:[]}]},
      {line:'c3',role:'lane',set:'dst_net8065',name:'Bank',enabled:true,order:2,active:'t3',primary:null,end:'block',off:'pair',fallback:{on:false,countries:null,locked:false},other_protocol:false,members:[{tunnel:'t3',proto:'wg',dev:'ovw3',server:'s2',countries:['de'],servers:['s2'],other:[],walk:[]}]}],
    removed:[{key:'lane:dst_net77',proto:'lane',name:'Old <lane>',host:null,port:null},{key:'wg:K',proto:'wg',name:'old',host:'203.0.113.9',port:51820}],last_edit:null,unsupported:['devices','dns_rework','lane_create']},over||{});
}
function mod(lang,answer){
  const log=[],dlgs=[],toasts=[];
  const ctx={t:(ru,en)=>lang==='ru'?ru:en,esc,fmtTime:()=>'12:00',toast:x=>toasts.push(x),later:f=>setTimeout(f,0),dlg:o=>{dlgs.push(o);return o;},
    rpcCall:(method,params)=>(...args)=>{const q={method};(params||[]).forEach((k,i)=>{q[k]=args[i];});log.push(plain(q));try{return Promise.resolve(answer(q,log));}catch(e){return Promise.reject(e);}}};
  const box={baseclass:{extend:o=>o},setTimeout,Promise};vm.createContext(box);
  const api=vm.runInContext('(function(){'+src.replace(/^\/\/.*\n'use strict';\n'require baseclass';\n/m,'')+'})()',box).create(Object.assign(ctx,{ownStatus:()=>ctx.rpcCall('ownvpn_status',[])()}));
  return {api,T:api._t,log,dlgs,toasts,open:()=>api.open(null,{}),calls:a=>log.filter(x=>x.action===a||(a==='servers_get'&&x.part==='servers'))};
}
const fakeD=checked=>{const d={said:[],q:()=>({checked}),say:x=>d.said.push(x)};return d;};
(async()=>{
  for(const lang of ['ru','en']){
    const ru=lang==='ru';
    // ---------- «Заменить копию из GL…»: the button follows the mode ----------
    let st=null,m=mod(lang,q=>(q.action==='servers_get'||q.part==='servers')?fixture({mode:'on'}):q.method==='ownvpn_status'?st:{});
    await m.open();let h=m.T.html();
    assert(/<button type="button" class="btn danger" data-sv="glrep" disabled>/.test(h),lang+' mode on: the replacement is switched off');
    assert(h.includes('data-sv-hint="glrep"'),lang+' mode on: the reason is shown');
    m.T.run('glrep');assert.strictEqual(m.dlgs.length,1,lang+' mode on: only an explanation');
    assert(!m.dlgs[0].buttons&&!/data-sv-rep/.test(m.dlgs[0].body),lang+' no confirmation offered with the mode on');
    assert.strictEqual(m.calls('replace').length,0,lang+' nothing sent');
    // mode off: a confirmation that must be ticked
    m=mod(lang,q=>(q.action==='servers_get'||q.part==='servers')?fixture():q.action==='replace'?{done:true,code:'VPN-OWN-173',why:null,rev:7}:q.method==='ownvpn_status'?st:{});
    await m.open();h=m.T.html();
    assert(/<button type="button" class="btn danger" data-sv="glrep">/.test(h)&&!h.includes('data-sv-hint="glrep"'),lang+' mode off: the replacement is offered');
    m.T.run('glrep');const D=m.dlgs[0];
    assert(/data-sv-rep="1"/.test(D.body)&&D.body.includes('/etc/homensai-ov/backup/')&&D.body.includes('VPN-OWN-323'),lang+' confirmation, backup named');
    assert(D.body.includes(ru?'пропадут':'are lost'),lang+' the owner is told what is lost');
    const no=fakeD(false);assert.strictEqual(D.buttons[1].fn(no),false,lang+' not ticked: the dialog stays');
    assert(no.said.length===1&&m.calls('replace').length===0,lang+' not ticked: nothing sent');
    st={store:{refresh:{code:'VPN-OWN-173'}}};
    D.buttons[1].fn(fakeD(true));for(let i=0;i<4;i++)await flush();
    assert.deepStrictEqual(m.calls('replace'),[{method:'ownvpn',action:'replace',base:7}],lang+' one call with the revision');
    assert(m.T.state().msg.includes('VPN-OWN-173'),lang+' started');
    st={store:{refresh:{code:'VPN-OWN-016'}}};
    for(let i=0;i<8;i++)await flush();
    assert(m.T.state().msg.includes('VPN-OWN-016')&&m.T.state().msg.includes('data-sv-msg="replace"'),lang+' the final code shown');
    assert(m.calls('servers_get').length>=2,lang+' the page reads the new copy');
    // a refusal: the reason named, the page re-reads
    m=mod(lang,q=>(q.action==='servers_get'||q.part==='servers')?fixture():q.action==='replace'?{done:false,code:'VPN-OWN-322',why:'revision',rev:8}:{});
    await m.open();m.T.run('glrep');m.dlgs[0].buttons[1].fn(fakeD(true));for(let i=0;i<4;i++)await flush();
    assert(m.T.state().msg.includes('VPN-OWN-322')&&m.T.state().msg.includes(ru?'копия на роутере изменилась':'the copy on the router changed')&&m.T.state().msg.includes(' bad'),lang+' refusal named');
    // a draft on the page: no replacement until it is saved or undone
    m=mod(lang,q=>(q.action==='servers_get'||q.part==='servers')?fixture():{});
    await m.open();m.T.run('ltoggle',{l:'c2',checked:false});m.T.run('glrep');
    assert(!m.dlgs[m.dlgs.length-1].buttons&&m.dlgs[m.dlgs.length-1].body.includes(ru?'несохранённые правки':'unsaved edits'),lang+' draft first');
    assert.strictEqual(m.calls('replace').length,0,lang+' draft: nothing sent');
    // ---------- «Удалить полосу…»: staged, sent last as lane_remove ----------
    m=mod(lang,q=>(q.action==='servers_get'||q.part==='servers')?fixture():q.action==='edit'?{done:true,code:'VPN-OWN-170',rev:8,results:[],leaving:[],notes:[]}:{});
    await m.open();m.T.run('view',{v:'rules'});h=m.T.html();
    assert.strictEqual((h.match(/data-sv="lrm"/g)||[]).length,2,lang+' a delete button on every lane');
    assert(h.includes(ru?'Удалённые вами полосы: 1':'Lanes removed by you: 1')&&h.includes('data-id="lane:dst_net77"')&&h.includes('Old &lt;lane&gt;')&&!h.includes('Old <lane>'),lang+' removed lanes listed, escaped');
    m.T.run('ltoggle',{l:'c2',checked:false});
    m.T.run('lrm',{l:'c2'});const L=m.dlgs[m.dlgs.length-1];
    assert(L.body.includes(ru?'через пару':'with the pair')&&L.body.includes('VPN-OWN-321'),lang+' the dialog says where the traffic goes');
    L.buttons[1].fn(fakeD(true));h=m.T.html();
    assert(h.includes(ru?'будет удалена после «Сохранить»':'will be deleted after «Save»')&&h.includes('data-sv="lrmundo"'),lang+' staged');
    assert.deepStrictEqual(Object.keys(m.T.state().E).sort(),['lrm:c2'],lang+' other edits of the lane dropped (no operation names a removed lane)');
    m.T.run('lrmundo',{l:'c2'});assert.deepStrictEqual(Object.keys(m.T.state().E),[],lang+' undone');
    m.T.run('lrm',{l:'c3'});m.dlgs[m.dlgs.length-1].buttons[1].fn(fakeD(true));m.T.run('rdown',{l:'c2'});m.T.run('restore',{id:'lane:dst_net77'});
    m.T.save();for(let i=0;i<4;i++)await flush();
    const ops=m.calls('edit')[0].ops;
    assert.deepStrictEqual(ops[ops.length-1],{op:'lane_remove',line:'c3'},lang+' the removal goes last');
    assert(ops.some(o=>o.op==='restore'&&o.key==='lane:dst_net77')&&ops.some(o=>o.op==='lane_order'),lang+' restore + order in the same batch');
    assert(ops.findIndex(o=>o.op==='lane_order')<ops.length-1,lang+' the order sees every lane');
    if(!ru){m.T.run('view',{v:'rules'});const all=m.T.html().replace(/Украина|>УК</g,'');assert(!/[А-Яа-яЁё]/.test(all),'EN has no Russian: '+((all.match(/.{30}[А-Яа-яЁё]+.{30}/)||[])[0]));}
  }
  console.log('PASS a12-86 lanes: replace the copy from GL, delete a lane, removed lanes');
})().catch(e=>{console.error(e);process.exit(1);});
