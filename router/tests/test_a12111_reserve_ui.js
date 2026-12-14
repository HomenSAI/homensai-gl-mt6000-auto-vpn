// a12-111 item 31 - blocker of -111: the reserve provider (NordVPN -> Proton) could not be chosen anywhere. The page «Серверы и линии»
// has the block «Резервный провайдер» (servers_get 'providers' = ov_servers.providers_view): the main provider, the reserve and its state
// (не выбран / готов / держим WG поднятым / несёт сеть), «Сделать резервным» / «Убрать резерв» staged behind «Сохранить» as the op
// provider_reserve, a refused provider named with its code (576 / 571), the failover settings rows as they run, how to add Proton; RU/EN;
// the Help topic own-reserve-provider. No browser, no router.
'use strict';
const fs=require('fs'),vm=require('vm'),path=require('path'),assert=require('assert');
const {ROOT,app}=require('./approved_page');
const number=app.ui_module.replace('dashboard','');
const src=fs.readFileSync(path.join(ROOT,'router/files/www/luci-static/resources/homensai-vpn/ovservers'+number+'.js'),'utf8');
const help=fs.readFileSync(path.join(ROOT,'router/files/www/luci-static/resources/homensai-vpn/help'+number+'.js'),'utf8');
const esc=s=>String(s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const flush=()=>new Promise(r=>setTimeout(r,10));
const plain=x=>JSON.parse(JSON.stringify(x));

const SET={provider_failover:1,provider_return_after:120,provider_bridge:1,provider_bridge_after:180,reserve_plan:1,reserve_keep:0};
function prov(over){
  return Object.assign({primary:'nordvpn',reserve:null,state:'none',code:null,bridge:false,for_s:null,members:[],keep:[],keep_kind:[],settings:SET,
    list:[{name:'nordvpn',title:'NordVPN',role:'primary',accounts:[],wg:6,ovpn:5,ok:false,why:'primary',code:'VPN-OWN-576'},
      {name:'other',title:'VPN',role:'none',accounts:[],wg:1,ovpn:0,ok:false,why:'same_account',code:'VPN-OWN-576'},
      {name:'proton',title:'Proton',role:'none',accounts:[{id:'wg:i3',kind:'wg',servers:1}],wg:1,ovpn:1,ok:true,why:null,code:null}]},over||{});
}
function fixture(p){
  return {done:true,code:null,api:1,rev:7,mode:'on',limits:{},order:{wg:{mode:'fastest',pin:null,ids:['s1']},ovpn:{mode:'list',pin:null,ids:[]}},
    accounts:[{id:'i1',provider:'nordvpn',servers:1}],profiles:[],
    servers:[{id:'s1',proto:'wg',name:'de1',host:'198.51.100.1',port:51820,transport:'udp',country:'de',account:'i1',enabled:true,usable:true,state:'carrier',lines:[{line:'c1',tunnel:'t1'}],carries:['c1'],reserves:[]}],
    lines:[{line:'c1',role:'pair',enabled:true,order:0,active:'t1',primary:'t1',end:'block',off:'pair',fallback:null,other_protocol:null,members:[{tunnel:'t1',proto:'wg',dev:'ovw1',server:'s1',servers:['s1'],other:[],walk:[]}]}],
    removed:[],last_edit:null,unsupported:['devices','dns_rework'],providers:p===undefined?prov():p};
}
function mod(lang,answer){
  const log=[],dlgs=[];
  const ctx={t:(ru,en)=>lang==='ru'?ru:en,esc,fmtTime:()=>'12:00',toast:()=>{},later:f=>setTimeout(f,0),dlg:o=>{dlgs.push(o);return o;},
    rpcCall:(method,params)=>(...args)=>{const q={method};(params||[]).forEach((k,i)=>{q[k]=args[i];});log.push(plain(q));try{return Promise.resolve(answer(q,log));}catch(e){return Promise.reject(e);}}};
  const box={baseclass:{extend:o=>o},setTimeout,Promise};vm.createContext(box);
  const api=vm.runInContext('(function(){'+src.replace(/^\/\/.*\n'use strict';\n'require baseclass';\n/m,'')+'})()',box).create(Object.assign(ctx,{ownStatus:()=>ctx.rpcCall('ownvpn_status',[])()}));
  return {api,T:api._t,log,dlgs,open:()=>api.open(null,{}),edits:()=>log.filter(x=>x.action==='edit')};
}
const block=h=>{const i=h.indexOf('data-sv-sec="reserve"');assert(i>=0,'the block is drawn');return h.slice(i,h.indexOf('</section>',i));};
(async()=>{
  for(const lang of ['ru','en']){
    const ru=lang==='ru';
    // not chosen: Proton may be the reserve, the main one and the same-account one are refused with their codes; the settings rows; how to add Proton
    let n=0;const m=mod(lang,q=>(q.action==='servers_get'||q.part==='servers')?fixture(n++?prov({reserve:'proton',state:'ready',members:['t3','v3'],keep:['t3'],keep_kind:['wg'],
      list:prov().list.map(x=>x.name==='proton'?Object.assign({},x,{role:'reserve'}):x)}):undefined):{done:true,code:'VPN-OWN-170',rev:8,results:[{i:0,code:'VPN-OWN-572',id:'proton'}],leaving:[],notes:[]});
    await m.open();let b=block(m.T.html());
    assert(b.includes(ru?'Резервный провайдер':'Reserve provider')&&b.includes(ru?'не выбран':'not chosen'),lang+' state: not chosen');
    assert(/data-sv="resv" data-v="proton"/.test(b)&&b.includes(ru?'Сделать резервным':'Make it the reserve'),lang+' Proton may be the reserve');
    assert(!/data-v="nordvpn"/.test(b)&&!/data-v="other"/.test(b),lang+' the main one is no row, the same account is refused');
    assert(b.includes('VPN-OWN-576')&&b.includes(ru?'тот же аккаунт':'the same account'),lang+' refused with 576 and the reason');
    for(const x of ru?['Возврат на основного после стабильной работы','Резерв как мост при долгом простое','120 с','через 180 с','Держать поднятым у резерва','Настройки › Свой VPN › Режим и мост']:
      ['Back to the main one after stable answers','Reserve as a bridge on a long outage','120 s','after 180 s','Keep up on the reserve','Settings › Own VPN › Mode and bridge'])assert(b.includes(x),lang+' settings row: '+x);
    assert(b.includes('.conf')&&b.includes(ru?'Загрузить файлы':'Load files')&&b.includes('VPN-OWN-569'),lang+' how to add Proton');
    if(!ru)assert(!/[А-Яа-яЁё]/.test(b),'EN block has no Russian: '+(b.match(/.{20}[А-Яа-яЁё]+.{20}/)||[])[0]);
    // «Сделать резервным»: staged (nothing written), named in the save bar, one op provider_reserve behind «Сохранить»
    m.T.run('resv',{v:'proton'});
    assert.strictEqual(m.edits().length,0,lang+' staged only');
    b=block(m.T.html());assert(b.includes(ru?'после «Сохранить»: Proton':'after «Save»: Proton'),lang+' the staged choice is shown');
    assert.deepStrictEqual(plain(m.T.build().ops),[{op:'provider_reserve',provider:'proton',on:true}],lang+' the op');
    m.T.run('resv',{v:''});assert.deepStrictEqual(Object.keys(m.T.state().E),[],lang+' back to the router value = no edit');
    m.T.run('resv',{v:'proton'});m.T.save();await flush();await flush();
    assert.strictEqual(m.edits().length,1,lang+' one write');assert.deepStrictEqual(m.edits()[0].ops,[{op:'provider_reserve',provider:'proton',on:true}]);
    // after the save: the reserve is Proton, ready; «Убрать резерв» stages the removal
    b=block(m.T.html());
    assert(b.includes(ru?'готов: поднимется':'ready: it comes up')&&/data-sv="resv" data-v=""/.test(b)&&b.includes(ru?'Убрать резерв':'Remove the reserve'),lang+' ready + remove');
    m.T.run('resv',{v:''});assert.deepStrictEqual(plain(m.T.build().ops),[{op:'provider_reserve',on:false}],lang+' remove op');
    // the states of the block
    for(const [p,want] of [[{state:'kept',keep_kind:['wg'],code:'VPN-OWN-567'},ru?'держим WireGuard поднятым':'keeping WireGuard up'],
      [{state:'carrying',for_s:300,code:'VPN-OWN-560'},ru?'несёт сеть — 5 мин':'carries the network — 5 min'],
      [{state:'carrying',bridge:true,code:'VPN-OWN-562'},ru?'несёт сеть как мост':'carries the network as a bridge'],
      [{state:'down',code:'VPN-OWN-565'},ru?'не отвечает':'does not answer'],
      [{state:'empty',code:'VPN-OWN-571'},ru?'не может':'cannot run'],[{state:'off'},ru?'выключен в настройках':'off in the settings']]){
      const s=mod(lang,q=>(q.action==='servers_get'||q.part==='servers')?fixture(prov(Object.assign({reserve:'proton'},p))):undefined);await s.open();
      const h=block(s.T.html());assert(h.includes(want),lang+' state '+p.state+': '+want);if(p.code)assert(h.includes(p.code),lang+' code '+p.code);
    }
    // a refusal of the router is named with its reason
    const r=mod(lang,q=>(q.action==='servers_get'||q.part==='servers')?fixture():{done:false,code:'VPN-OWN-193',why:'ops',rev:7,errors:[{i:0,field:'provider',code:'VPN-OWN-571',why:'no_servers'}]});
    await r.open();r.T.run('resv',{v:'proton'});r.T.save();await flush();await flush();
    const h=r.T.html();assert(h.includes('VPN-OWN-571')&&h.includes(ru?'нет ни одного своего включённого сервера':'no switched-on server of its own'),lang+' refusal named');
    // an older backend without 'providers': no block, nothing breaks
    const o=mod(lang,q=>(q.action==='servers_get'||q.part==='servers')?fixture(null):undefined);await o.open();assert(!o.T.html().includes('data-sv-sec="reserve"'),lang+' no block without providers');
  }
  // Help: the topic, both languages, how to add Proton and the codes
  assert(help.includes('own-reserve-provider')&&help.includes('Make it the reserve')&&help.includes('Сделать резервным'),'Help topic');
  for(const c of ['VPN-OWN-560','VPN-OWN-561','VPN-OWN-563','VPN-OWN-566','VPN-OWN-569','VPN-OWN-571','VPN-OWN-572','VPN-OWN-576'])assert(help.includes(c),'Help names '+c);
  console.log('PASS a12-111 reserve provider block');
})().catch(e=>{console.error(e);process.exit(1);});
