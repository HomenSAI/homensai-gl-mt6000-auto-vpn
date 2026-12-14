// «Свой VPN → Серверы и линии» a12-111 (owner 30.11, BACKLOG-110 items 30 + 28): a .ovpn of a NEW provider / account creates a new OpenVPN
// account from the page - the preview rows (group, login needed / from the file, provider, Mullvad warning), the login form gate, the draft
// operations (the login only in the add of the new account, never in the page), the provider profile of each OpenVPN profile (provider,
// pace, sessions, marks «замерено» / «не замерено» / «предложение, ждёт решения владельца») and its override (op provider). RU/EN, escaping.
'use strict';
const fs=require('fs'),vm=require('vm'),path=require('path'),assert=require('assert');
const {ROOT,app}=require('./approved_page');
const number=app.ui_module.replace('dashboard','');
const src=fs.readFileSync(path.join(ROOT,'router/files/www/luci-static/resources/homensai-vpn/ovservers'+number+'.js'),'utf8');
const esc=s=>String(s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const plain=x=>JSON.parse(JSON.stringify(x));

assert(!/localStorage|sessionStorage/.test(src),'a login is never stored in the browser');
assert(/type="password" data-lgp autocomplete="new-password"/.test(src),'the password field is masked');

const NORD={provider:'nordvpn',plan:null,by:'auto',pace:null,window:null,gap:null,pace_mark:'measured',info_pace:5,info_window:600,info_gap:60,
  info_src:'NordVPN OpenVPN, 30.11.2026, -109, MT3000',decided:false,sessions:1,sessions_mark:'owner',plan_known:true,ovpn:true,ovpn_end:null,
  pace_now:6,window_now:600,gap_now:120,pace_by:'settings'};
const PROTON={provider:'proton',plan:'free',by:'file',pace:null,window:null,gap:null,pace_mark:'none',info_pace:3,info_window:600,info_gap:null,info_src:null,
  decided:false,sessions:1,sessions_mark:'official',plan_known:true,ovpn:true,ovpn_end:null,pace_now:6,window_now:600,gap_now:120,pace_by:'settings'};
function fixture(){
  const S=(id,x)=>Object.assign({id,proto:'ovpn',name:'n-'+id,host:'198.51.100.'+id.slice(1),host_name:null,port:1194,transport:'udp',country:'de',profiles:['v1'],origin:'gl',
    enabled:true,usable:true,code:null,leaving:null,state:'alive',pause_left:null,n:1,lines:[],carries:[],reserves:[],answers:1,failures:0,first_answer_s:.3,ping_ms:null,ping_ago:null},x||{});
  return {done:true,code:null,api:1,rev:7,mode:'on',limits:{servers_per_wg:32,servers_total:256,ops:200,name:64},
    order:{wg:{mode:'fastest',mode_own:false,pin:null,ids:[]},ovpn:{mode:'list',mode_own:true,pin:null,ids:['h1','h2']}},
    accounts:[],profiles:[{id:'v1',servers:1,login:true,x509:true,origin:'gl',provider:NORD,sessions_open:1},{id:'v3',servers:1,login:true,x509:false,origin:'file',provider:PROTON}],
    servers:[S('h1'),S('h2',{profiles:['v3'],country:'ch'})],
    lines:[{line:'c1',role:'pair',set:null,name:null,enabled:true,order:0,active:'v1',primary:'v1',end:'block',off:'pair',fallback:null,other_protocol:true,
      members:[{tunnel:'v1',proto:'ovpn',dev:'ovo1',server:'h1',countries:null,servers:['h1'],other:[],walk:[]}]}],
    removed:[],last_edit:null,unsupported:[]};
}
function mod(lang,answer){
  const log=[],dlgs=[];
  const ctx={t:(ru,en)=>lang==='ru'?ru:en,esc,fmtTime:()=>'12:00',toast:()=>{},later:f=>setTimeout(f,0),dlg:o=>{dlgs.push(o);return o;},
    rpcCall:(method,params)=>(...args)=>{const q={method};(params||[]).forEach((k,i)=>{q[k]=args[i];});log.push(plain(q));return Promise.resolve(answer(q,log));}};
  const box={baseclass:{extend:o=>o},setTimeout,Promise};vm.createContext(box);
  const api=vm.runInContext('(function(){'+src.replace(/^\/\/.*\n'use strict';\n'require baseclass';\n/m,'')+'})()',box).create(Object.assign(ctx,{ownStatus:()=>ctx.rpcCall('ownvpn_status',[])()}));
  return {api,T:api._t,log,dlgs,open:()=>api.open(null,{}),edits:()=>log.filter(x=>x.action==='edit')};
}
const ok=q=>(q.action==='servers_get'||q.part==='servers')?fixture():{done:true,code:'VPN-OWN-170',rev:8,results:[],leaving:[],notes:[]};
const ROWS={items:[
  {n:0,file:'proton-ch-free-1.udp.ovpn',type:'ovpn',result:'new',code:'VPN-OWN-177',host:'198.51.100.181',port:5060,transport:'udp',account_new:true,group:'p1',login:'need',provider:'proton',plan:'free'},
  {n:1,file:'proton-ch-free-1.udp.ovpn',type:'ovpn',result:'new',code:'VPN-OWN-177',host:'198.51.100.181',port:1194,transport:'udp',account_new:true,group:'p1',login:'need',provider:'proton',plan:'free'},
  {n:2,file:'own.ovpn',type:'ovpn',result:'new',code:'VPN-OWN-177',host:'198.51.100.183',port:443,transport:'udp',account_new:true,group:'p2',login:'file',provider:'proton',plan:null},
  {n:3,file:'mullvad.ovpn',type:'ovpn',result:'new',code:'VPN-OWN-177',host:'198.51.100.190',port:1194,transport:'udp',account_new:true,group:'p3',login:'need',provider:'mullvad',warn:'VPN-OWN-582'},
  {n:4,file:'nl9.ovpn',type:'ovpn',result:'account',code:'VPN-OWN-177',host:'198.51.100.99',port:443,transport:'tcp',account_new:false,profile:'v1'}]};
(async()=>{
  for(const lang of ['ru','en']){
    const ru=lang==='ru';
    const m=mod(lang,ok);await m.open();
    // ---------- the profiles: provider, pace, sessions, marks ----------
    const h=m.T.html();
    assert(h.includes('data-profiles')&&h.includes('data-profile="v3"')&&h.includes('data-sv="prov" data-id="v1"'),lang+' every OpenVPN profile with its provider button');
    assert(h.includes(ru?'замерено: 5 входов за 10 мин, промежуток ≥ 60 с — NordVPN OpenVPN, 30.11.2026, -109, MT3000':'measured: 5 logins per 10 min, gap ≥ 60 s — NordVPN OpenVPN, 30.11.2026, -109, MT3000'),lang+' NordVPN: the measurement as information');
    assert(h.includes(ru?'темп входов: 6 за 10 мин, промежуток ≥ 120 с (настройки модуля)':'login pace: 6 per 10 min, gap ≥ 120 s (module settings)'),lang+' the pace that really runs: the module settings');
    assert((h.match(ru?/предложение, ждёт решения владельца/g:/a proposal awaiting the owner's decision/g)||[]).length>=2,lang+' the proposal mark');
    assert(h.includes(ru?'не замерено (предложение: 3 входов за 10 мин)':'not measured (proposal: 3 logins per 10 min)'),lang+' Proton: not measured');
    assert(h.includes(ru?'сеансов одновременно: не больше 1 (официально)':'simultaneous sessions: at most 1 (official)')&&h.includes('Proton VPN Free'),lang+' Proton Free: 1 session');
    assert(h.includes(ru?'создан из файла .ovpn':'made from an .ovpn file'),lang+' the account made on the page');
    // a12-111 onesession (owner 01.12): one OpenVPN session per NordVPN account, the count per account
    assert(h.includes(ru?'сессий OpenVPN: 1 из 1':'OpenVPN sessions: 1 of 1')&&h.includes(ru?'не больше 1 (решение владельца 01.12)':'at most 1 (owner\'s decision 01.12)'),lang+' «сессий OpenVPN: 1 из 1»');
    {const i3=h.indexOf('data-profile="v3"');assert(i3>0&&!h.slice(i3,h.indexOf('</li>',i3)).includes('data-sess'),lang+' no count without the router\'s number');}
    if(!ru)assert(!/[А-Яа-яЁё]/.test(h),'EN has no Russian: '+((h.match(/.{30}[А-Яа-яЁё]+.{30}/)||[])[0]));
    // ---------- a12-111 onesession (owner 01.12 ~12:40 / ~12:45): the sessions 1..20 per account, «нужно N, разрешено M» ----------
    const nt=m.T.needTx({sessions_need:{need:2,allowed:1,wait:['c1']}});
    assert(nt.includes(ru?'нужно 2, разрешено 1':'needed 2, allowed 1')&&nt.includes('VPN-OWN-587')&&nt.includes('data-need-warn'),lang+' N > M: the warning on the account');
    assert(!m.T.needTx({sessions_need:{need:1,allowed:1,wait:[]}}).includes('data-need-warn')&&m.T.needTx({})==='',lang+' N <= M: no warning; unknown: nothing');
    const sd=m.T.sessDlg('v1');assert(sd&&/data-sn/.test(sd.body),lang+' the sessions dialog');
    const bad=[];assert.strictEqual(sd.buttons[1].fn({q:s=>s==='[data-sn]'?{value:'21'}:{set textContent(v){bad.push(v);}}}),false,lang+' 21 refused');
    assert(bad.length===1,lang+' the reason shown');
    sd.buttons[1].fn({q:()=>({value:'2'})});
    assert.deepStrictEqual(plain(m.T.build().ops),[{op:'sessions',profile:'v1',sessions:2}],lang+' op sessions');
    m.T.sessDlg('v1').buttons[1].fn({q:()=>({value:''})});
    assert.deepStrictEqual(plain(m.T.build().ops),[],lang+' back to the default: no edit');
    // ---------- the override (staged, one op provider) ----------
    const d=m.T.provDlg('v3');assert(d&&/data-pv/.test(d.body)&&/VPN-OWN-583/.test(d.body),lang+' the provider dialog');
    d.buttons[1].fn({q:()=>({value:'proton:plus'})});
    assert(m.T.html().includes(ru?'в черновике: Proton VPN Plus':'in the draft: Proton VPN Plus'),lang+' the draft is shown');
    let ops=m.T.build().ops;assert.deepStrictEqual(plain(ops),[{op:'provider',profile:'v3',provider:'proton',plan:'plus'}],lang+' op provider');
    m.T.provDlg('v3').buttons[1].fn({q:()=>({value:'auto'})});
    assert.deepStrictEqual(plain(m.T.build().ops),[],lang+' back to the router value (the detection): no edit');
    m.T.provDlg('v1').buttons[1].fn({q:()=>({value:'nordvpn'})});
    assert.deepStrictEqual(plain(m.T.build().ops),[{op:'provider',profile:'v1',provider:'nordvpn',plan:''}],lang+' a provider chosen by hand');
    // ---------- the upload rows and the login gate ----------
    const it=m.T.parseItems(ROWS,'tok');
    assert.deepStrictEqual(plain(it.map(x=>[x.ok,x.group,x.login,x.provider])),[[true,'tok:p1','need','proton'],[true,'tok:p1','need','proton'],[true,'tok:p2','file','proton'],[true,'tok:p3','need','mullvad'],[true,'','need','other']]);
    assert(!m.T.lgReady(it,{})&&!m.T.lgReady(it,{'tok:p1':{user:'u',pass:''}})&&m.T.lgReady([it[2],it[4]],{}),lang+' a needed login gates the add; a file login does not');
    assert(m.T.lgReady(it,{'tok:p1':{user:'tester+b:0',pass:'x'},'tok:p3':{user:'m',pass:'y'}}),lang+' every new account filled');
    const m2=mod(lang,ok);await m2.open();
    m2.T.addParsed([it[0],it[1],it[2],it[4]],['v1'],{'tok:p1':{user:'tester+b:0',pass:'fake-pass',prov:'proton:plus'},'tok:p2':{user:'',pass:'',prov:'auto'}});
    ops=m2.T.build().ops;
    assert.deepStrictEqual(plain(ops.map(o=>[o.from.n,o.lines,o.login||null,o.provider||null,o.plan===undefined?null:o.plan])),
      [[0,[],{user:'tester+b:0',password:'fake-pass'},'proton','plus'],[1,[],{user:'tester+b:0',password:'fake-pass'},'proton','plus'],[2,[],null,null,null],[4,['v1'],null,null,null]],
      lang+' the new account: no line of another profile, the login only in its adds, the override');
    const hh=m2.T.html();assert(!hh.includes('fake-pass')&&!hh.includes('tester+b:0'),lang+' the login is never displayed');
    // the escaping of the rows (a file name / provider from the router)
    const evil='"><img src=x onerror=1>';
    const e2=m.T.parseItems({items:[Object.assign({},ROWS.items[0],{file:evil,provider:evil,group:evil,login:evil,warn:evil})]},'tok');
    assert.strictEqual(e2[0].login,'need',lang+' an unknown login mark = need');
    assert(!m.T.provTx({provider:evil,plan:evil,info_src:evil,pace_mark:'measured',info_pace:1}).includes('<img'),lang+' provTx escapes');
  }
  console.log('PASS: a12-111 new OpenVPN account from .ovpn + provider profile (RU/EN)');
})().catch(e=>{console.error(e);process.exit(1);});
